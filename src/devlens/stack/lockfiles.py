"""Reading the exact versions pinned by lockfiles (Day 11, D-085).

``package-lock.json`` / ``npm-shrinkwrap.json``, ``yarn.lock`` (classic and Berry),
``pnpm-lock.yaml``, ``uv.lock``, ``poetry.lock`` and ``Gemfile.lock`` are parsed as data, like the
manifests: nothing is resolved or installed (ADR 0006). The two YAML formats are written by a
tool in one fixed layout, so a small line reader is enough and gives the line of each package.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

from devlens.report import (
    Dependency,
    Ecosystem,
    FileEntry,
    FileOrigin,
    FileStatus,
    Finding,
    Location,
    Severity,
)
from devlens.stack.manifests import ManifestError, normalize_python_name, parse_gemfile_lock


class Origin(Enum):
    """Where a locked package comes from: only ``REGISTRY`` ones are looked up online."""

    REGISTRY = "registry"
    #: A registry that is not the public one: its package names are never sent anywhere.
    PRIVATE = "private"
    #: Git, a URL or a file.
    OTHER = "other"
    #: Part of the repository itself (a workspace member, a path dependency).
    LOCAL = "local"


@dataclass(frozen=True)
class LockedPackage:
    name: str
    version: str
    line: int | None = None
    origin: Origin = Origin.REGISTRY


@dataclass
class Lockfile:
    path: str
    ecosystem: Ecosystem
    packages: list[LockedPackage] = field(default_factory=list)
    #: How a direct dependency is found: ``(folder of the manifest relative to the lockfile,
    #: name, declared range)`` -> the package, or ``None`` when the lockfile does not know it.
    find: Callable[[str, str, str | None], LockedPackage | None] = lambda _f, _n, _v: None

    @property
    def folder(self) -> str:
        return self.path.rpartition("/")[0]


_PUBLIC_HOSTS = {
    Ecosystem.NPM: frozenset({"registry.npmjs.org", "registry.yarnpkg.com"}),
    Ecosystem.PYPI: frozenset({"pypi.org", "pypi.python.org", "files.pythonhosted.org"}),
    Ecosystem.RUBYGEMS: frozenset({"rubygems.org", "index.rubygems.org", "www.rubygems.org"}),
}
_SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.+-]+)?$")


def _url_origin(url: str, ecosystem: Ecosystem) -> Origin:
    if url.startswith(("file:", "link:", "portal:")):
        return Origin.LOCAL
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or parts.path.endswith(".git"):
        return Origin.OTHER
    if parts.hostname in _PUBLIC_HOSTS[ecosystem]:
        return Origin.REGISTRY
    if parts.hostname in {"github.com", "codeload.github.com", "gitlab.com", "bitbucket.org"}:
        return Origin.OTHER
    return Origin.PRIVATE


# ---------------------------------------------------------------- npm


def _package_lock(path: str, text: str) -> Lockfile:
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as error:
        raise ManifestError(str(error)) from None
    if not isinstance(data, dict):
        raise ManifestError("the top level is not an object")
    lock = Lockfile(path, Ecosystem.NPM)
    by_place: dict[str, LockedPackage] = {}
    packages = data.get("packages")
    members = {""}
    if isinstance(packages, dict):  # lockfileVersion 2 and 3
        lines = _json_key_lines(text)
        for place, entry in packages.items():
            if not isinstance(entry, dict):
                continue
            if "node_modules/" not in place:
                members.add(place)
                continue
            name = entry.get("name") or place.rpartition("node_modules/")[2]
            found = _npm_entry(name, entry, lines.get(place))
            if found:
                by_place[place] = found
    else:
        _package_lock_v1(data.get("dependencies"), "", by_place, 0)
    lock.packages = list(by_place.values())

    def find(folder: str, name: str, _declared: str | None) -> LockedPackage | None:
        if folder not in members:
            return None
        # Node's lookup: the node_modules of the member, then of every folder above it.
        for parent in _up(folder):
            place = f"{parent}/node_modules/{name}" if parent else f"node_modules/{name}"
            if place in by_place:
                return by_place[place]
        return None

    lock.find = find
    return lock


def _npm_entry(name: object, entry: Mapping[str, Any], line: int | None) -> LockedPackage | None:
    if not isinstance(name, str):
        return None
    if entry.get("link"):
        return LockedPackage(name, "", line, Origin.LOCAL)
    version = entry.get("version")
    if not isinstance(version, str):
        return None
    alias = re.match(r"^npm:(.+)@([^@]+)$", version)  # lockfileVersion 1 aliases
    if alias:
        name, version = alias[1], alias[2]
    resolved = entry.get("resolved")
    origin = Origin.REGISTRY if _SEMVER.match(version) else Origin.OTHER
    if origin is Origin.REGISTRY and isinstance(resolved, str):
        origin = _url_origin(resolved, Ecosystem.NPM)
    return LockedPackage(name, version, line, origin)


def _package_lock_v1(
    dependencies: object, parent: str, by_place: dict[str, LockedPackage], depth: int
) -> None:
    if not isinstance(dependencies, dict) or depth > 100:
        return
    for name, entry in dependencies.items():
        if not isinstance(entry, dict):
            continue
        place = f"{parent}node_modules/{name}"
        if found := _npm_entry(name, entry, None):
            by_place[place] = found
        _package_lock_v1(entry.get("dependencies"), f"{place}/", by_place, depth + 1)


_JSON_KEY = re.compile(r'^\s*"([^"]*node_modules/[^"]+)": \{')


def _json_key_lines(text: str) -> dict[str, int]:
    lines: dict[str, int] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if match := _JSON_KEY.match(line):
            lines.setdefault(match[1], number)
    return lines


def _up(folder: str) -> Iterator[str]:
    """``a/b`` -> ``a/b``, ``a``, ``""``."""
    while folder:
        yield folder
        folder = folder.rpartition("/")[0]
    yield ""


# ---------------------------------------------------------------- YAML, as the tools write it

_YAML_KEY = re.compile(r"""^( *)(?:'((?:[^']|'')*)'|"([^"]*)"|([^\s'"#-].*?)):(?:\s+(.*))?$""")


def _yaml(text: str) -> Iterator[tuple[tuple[str, ...], str, int]]:
    """``(path of keys, value, line)`` of every ``key: value`` line of block mappings."""
    stack: list[tuple[int, str]] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        if line.startswith("---"):
            stack = []
            continue
        if line.lstrip().startswith("? "):  # a key too long for one line of its own
            line = line.replace("? ", "", 1) + ":"
        match = _YAML_KEY.match(line)
        if not match:
            continue
        indent = len(match[1])
        key = match[2].replace("''", "'") if match[2] is not None else match[3] or match[4] or ""
        while stack and stack[-1][0] >= indent:
            stack.pop()
        stack.append((indent, key))
        yield tuple(k for _, k in stack), (match[5] or "").strip("'\""), number


# ---------------------------------------------------------------- pnpm

_PNPM_SECTIONS = frozenset({"dependencies", "devDependencies", "optionalDependencies"})
#: ``/@babel/core/7.1.0`` (v5), ``/@babel/core@7.1.0(peer@1)`` (v6), ``@babel/core@7.1.0`` (v9).
_PNPM_PACKAGE = re.compile(r"^/?((?:@[^/@]+/)?[^/@]+)[@/](\d[^(_/]*)(?:[(_].*)?$")


def _pnpm_lock(path: str, text: str) -> Lockfile:
    lock = Lockfile(path, Ecosystem.NPM)
    packages: dict[tuple[str, str], LockedPackage] = {}
    direct: dict[tuple[str, str], str] = {}
    current: LockedPackage | None = None
    for keys, value, line in _yaml(text):
        if keys[0] == "packages":
            if len(keys) == 2:
                match = _PNPM_PACKAGE.match(keys[1])
                current = None
                if match and _SEMVER.match(match[2]):
                    current = LockedPackage(match[1], match[2], line)
                    packages.setdefault((current.name, current.version), current)
            elif len(keys) == 3 and keys[2] == "resolution" and current:
                tarball = re.search(r"tarball: ([^,}\s]+)", value)
                if tarball:
                    origin = _url_origin(tarball[1], Ecosystem.NPM)
                    key = (current.name, current.version)
                    packages[key] = LockedPackage(*key, current.line, origin)
            continue
        # ``importers`` / <folder> / <section> / <name> [/ version], or without the first two.
        folder, rest = (
            (keys[1], keys[2:]) if keys[0] == "importers" and len(keys) > 1 else (".", keys)
        )
        if len(rest) < 2 or rest[0] not in _PNPM_SECTIONS:
            continue
        if (len(rest) == 2 and value) or (len(rest) == 3 and rest[2] == "version"):
            direct["" if folder == "." else folder, rest[1]] = value
    lock.packages = list(packages.values())

    def find(folder: str, name: str, _declared: str | None) -> LockedPackage | None:
        version = direct.get((folder, name))
        if version is None:
            return None
        if version.startswith(("link:", "file:")):
            return LockedPackage(name, "", None, Origin.LOCAL)
        # ``real@2.0.0`` is an alias; ``1.0.0(react@18.0.0)`` a version with its peers.
        alias = None if version[:1].isdigit() else _PNPM_PACKAGE.match(version)
        real = (alias[1], alias[2]) if alias else (name, re.split(r"[(_]", version, maxsplit=1)[0])
        return packages.get(real) or LockedPackage(name, "", None, Origin.OTHER)

    lock.find = find
    return lock


# ---------------------------------------------------------------- yarn


def _yarn_lock(path: str, text: str) -> Lockfile:
    berry = re.search(r"^__metadata:", text, re.M) is not None
    entries = _yarn_berry(text) if berry else _yarn_classic(text)
    lock = Lockfile(path, Ecosystem.NPM)
    by_descriptor: dict[str, LockedPackage] = {}
    for descriptors, package in entries:
        lock.packages.append(package)
        for descriptor in descriptors:
            by_descriptor[descriptor] = package

    def find(_folder: str, name: str, declared: str | None) -> LockedPackage | None:
        wanted = declared or "*"
        return by_descriptor.get(f"{name}@{wanted}") or by_descriptor.get(f"{name}@npm:{wanted}")

    lock.find = find
    return lock


def _split_descriptors(key: str) -> list[str]:
    return [part.strip().strip('"') for part in key.split(", ")]


def _descriptor_name(descriptor: str) -> str:
    """``@babel/core@^7`` -> ``@babel/core``; ``foo@npm:bar@^1`` (an alias) -> ``bar``."""
    name, _, wanted = descriptor[1:].partition("@")
    name = descriptor[0] + name
    alias = re.match(r"^npm:((?:@[^/@]+/)?[A-Za-z][^/@]*)@", wanted)
    return alias[1] if alias else name


def _yarn_classic(text: str) -> Iterator[tuple[list[str], LockedPackage]]:
    descriptors: list[str] = []
    line, version = 0, ""

    def entry(origin: Origin) -> tuple[list[str], LockedPackage]:
        return descriptors, LockedPackage(_descriptor_name(descriptors[0]), version, line, origin)

    for number, raw in enumerate(text.splitlines(), start=1):
        if raw and not raw[0].isspace() and raw[0] != "#" and raw.rstrip().endswith(":"):
            if descriptors and version:  # no ``resolved``: a file or offline mirror
                yield entry(Origin.OTHER)
            descriptors, line, version = _split_descriptors(raw.rstrip()[:-1]), number, ""
        elif raw.startswith("  version ") and descriptors:
            version = raw.split(None, 1)[1].strip().strip('"')
        elif raw.startswith("  resolved ") and descriptors and version:
            url = raw.split(None, 1)[1].strip().strip('"')
            yield entry(_url_origin(url, Ecosystem.NPM))
            descriptors, version = [], ""
    if descriptors and version:
        yield entry(Origin.OTHER)


def _yarn_berry(text: str) -> Iterator[tuple[list[str], LockedPackage]]:
    version = ""
    line = 0
    for keys, value, number in _yaml(text):
        if len(keys) == 1:
            version, line = "", number
        elif len(keys) == 2 and keys[1] == "version":
            version = value
        elif len(keys) == 2 and keys[1] == "resolution":
            name, _, reference = value[1:].partition("@")
            name = value[:1] + name
            if reference.startswith(("workspace:", "link:", "portal:", "file:")):
                origin = Origin.LOCAL
            elif "__archiveUrl=" in reference:  # a registry that serves its own tarball URLs
                origin = Origin.PRIVATE
            elif reference.startswith("npm:"):
                origin = Origin.REGISTRY
            elif reference.startswith("patch:"):
                continue  # the package it patches has its own entry
            else:
                origin = Origin.OTHER
            yield _split_descriptors(keys[0]), LockedPackage(name, version, line, origin)


# ---------------------------------------------------------------- Python


def _toml_packages(text: str) -> list[tuple[dict[str, Any], int | None]]:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ManifestError(str(error)) from None
    packages = data.get("package")
    if not isinstance(packages, list):
        return []
    starts = [n for n, li in enumerate(text.splitlines(), start=1) if li.strip() == "[[package]]"]
    lines: Sequence[int | None] = starts if len(starts) == len(packages) else [None] * len(packages)
    return [(p, n) for p, n in zip(packages, lines, strict=True) if isinstance(p, dict)]


def _python_lock(
    path: str, text: str, origin_of: Callable[[Mapping[str, Any]], Origin]
) -> tuple[Lockfile, set[str]]:
    """The lockfile and the folders of the projects it was made for."""
    lock = Lockfile(path, Ecosystem.PYPI)
    members = {""}
    by_name: dict[str, LockedPackage] = {}
    for entry, line in _toml_packages(text):
        name, version = entry.get("name"), entry.get("version")
        source = entry.get("source")
        source = source if isinstance(source, Mapping) else {}
        origin = origin_of(source)
        if origin is Origin.LOCAL:
            for value in source.values():
                if isinstance(value, str):
                    members.add("" if value == "." else value.strip("/"))
        if not isinstance(name, str):
            continue
        package = LockedPackage(
            normalize_python_name(name), version if isinstance(version, str) else "", line, origin
        )
        lock.packages.append(package)
        # Several versions (one per platform or Python): the last is the newest.
        by_name[package.name] = package

    def find(folder: str, name: str, _declared: str | None) -> LockedPackage | None:
        return by_name.get(name) if folder in members else None

    lock.find = find
    return lock, members


def _uv_lock(path: str, text: str) -> Lockfile:
    def origin(source: Mapping[str, Any]) -> Origin:
        if isinstance(source.get("registry"), str):
            url = source["registry"]
            return _url_origin(url, Ecosystem.PYPI) if "://" in url else Origin.OTHER
        if source.keys() & {"virtual", "editable", "directory"}:
            return Origin.LOCAL
        return Origin.OTHER

    return _python_lock(path, text, origin)[0]


def _poetry_lock(path: str, text: str) -> Lockfile:
    def origin(source: Mapping[str, Any]) -> Origin:
        kind = source.get("type")
        if kind is None:
            return Origin.REGISTRY
        if kind == "directory":
            return Origin.LOCAL
        if kind == "legacy":
            return _url_origin(str(source.get("url", "")), Ecosystem.PYPI)
        return Origin.OTHER

    lock, _ = _python_lock(path, text, origin)
    inner = lock.find
    # Poetry has no workspaces: the lockfile is only for the manifest next to it.
    lock.find = lambda folder, name, declared: None if folder else inner(folder, name, declared)
    return lock


# ---------------------------------------------------------------- Ruby

_GEM_PLACE = re.compile(r"^    ([^\s(]+) \(([^)\s]+)\)\s*$")


def _gemfile_lock(path: str, text: str) -> Lockfile:
    lock = Lockfile(path, Ecosystem.RUBYGEMS)
    origin = Origin.OTHER
    seen: set[tuple[str, str]] = set()
    by_name: dict[str, LockedPackage] = {}
    resolved = parse_gemfile_lock(text)
    for number, line in enumerate(text.splitlines(), start=1):
        if line and not line[0].isspace():
            origin = {"GEM": Origin.REGISTRY, "PATH": Origin.LOCAL}.get(line.strip(), Origin.OTHER)
        elif line.startswith("  remote: ") and origin in (Origin.REGISTRY, Origin.PRIVATE):
            origin = _url_origin(line.split(None, 1)[1].strip(), Ecosystem.RUBYGEMS)
        elif match := _GEM_PLACE.match(line):
            version = match[2].split("-", 1)[0]
            if (match[1], version) not in seen:  # once per platform
                seen.add((match[1], version))
                package = LockedPackage(match[1], version, number, origin)
                lock.packages.append(package)
                if resolved.get(match[1], ("", 0))[0] == version:
                    by_name.setdefault(match[1], package)
    # Only the manifests next to it: a gem inside a repository has its own bundle.
    lock.find = lambda folder, name, _declared: None if folder else by_name.get(name)
    return lock


# ---------------------------------------------------------------- the repository's lockfiles

_PARSERS: dict[str, Callable[[str, str], Lockfile]] = {
    "package-lock.json": _package_lock,
    "npm-shrinkwrap.json": _package_lock,
    "yarn.lock": _yarn_lock,
    "pnpm-lock.yaml": _pnpm_lock,
    "uv.lock": _uv_lock,
    "poetry.lock": _poetry_lock,
    "Gemfile.lock": _gemfile_lock,
}


def parse_lockfile(path: str, text: str) -> Lockfile:
    return _PARSERS[PurePosixPath(path).name](path, text)


def read_lockfiles(root: Path, files: Sequence[FileEntry]) -> tuple[list[Lockfile], list[Finding]]:
    """Every supported lockfile outside vendored folders, and one finding for each unreadable
    one: its packages could not be checked, which must not go unnoticed."""
    locks: list[Lockfile] = []
    findings: list[Finding] = []
    for entry in files:
        name = PurePosixPath(entry.path).name
        if name not in _PARSERS or entry.origin is FileOrigin.VENDORED:
            continue
        problem: str | None = None
        if entry.status is FileStatus.OK:
            try:
                text = (root / entry.path).read_bytes().decode("utf-8", errors="replace")
                locks.append(parse_lockfile(entry.path, text.removeprefix("\ufeff")))
            except (ManifestError, OSError) as error:
                problem = f"{entry.path} could not be read: {error}"
        elif entry.status is FileStatus.TOO_LARGE:
            problem = (
                f"{entry.path} is larger than the file size limit, so its packages were not "
                "checked (raise --max-file-size)"
            )
        if problem:
            findings.append(
                Finding(
                    rule_id="deps.unread-lockfile",
                    severity=Severity.LOW,
                    message=problem,
                    location=Location(path=entry.path),
                )
            )
    return locks, findings


def find_locked(
    dependency: Dependency, locks: Sequence[Lockfile]
) -> tuple[Lockfile, LockedPackage] | None:
    """The package a declared dependency resolved to: the lockfile in the folder of its
    manifest or, for workspaces, the closest one above that knows the manifest."""
    if PurePosixPath(dependency.manifest).name.endswith((".txt", "Pipfile")):
        return None  # never pinned by uv.lock or poetry.lock
    folder = dependency.manifest.rpartition("/")[0]
    for parent in _up(folder):
        for lock in locks:
            if lock.folder != parent or lock.ecosystem is not dependency.ecosystem:
                continue
            relative = folder[len(parent) :].strip("/")
            if found := lock.find(relative, dependency.name, dependency.version):
                return lock, found
    return None


__all__ = [
    "LockedPackage",
    "Lockfile",
    "Origin",
    "find_locked",
    "parse_lockfile",
    "read_lockfiles",
]
