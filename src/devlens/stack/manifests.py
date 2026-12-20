"""Reading the dependencies declared in package manifests (D-043).

Manifests are parsed as data (JSON, TOML or a few line patterns): nothing is executed, resolved
or installed (ADR 0006). A ``Gemfile`` and a ``.gemspec`` are Ruby code, so only their plain
``gem "name"`` and ``add_dependency "name"`` lines are read; anything computed at run time is
ignored.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Callable, Iterator, Mapping
from pathlib import PurePosixPath
from typing import Any

from devlens.report import Dependency, DependencyScope, Ecosystem

RUNTIME, DEV, OPTIONAL, PEER = (
    DependencyScope.RUNTIME,
    DependencyScope.DEV,
    DependencyScope.OPTIONAL,
    DependencyScope.PEER,
)


class ManifestError(ValueError):
    """The manifest could not be parsed."""


Parser = Callable[[str, str], list[Dependency]]


def parser_for(path: str) -> Parser | None:
    name = PurePosixPath(path).name
    if name in _BY_NAME:
        return _BY_NAME[name]
    if name.endswith(".gemspec"):
        return parse_gemspec
    parent = PurePosixPath(path).parent.name
    if name.endswith(".txt") and (name.startswith("requirements") or parent == "requirements"):
        return parse_requirements
    return None


# ---------------------------------------------------------------- Python

_PEP508_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$")


def normalize_python_name(name: str) -> str:
    """PEP 503: ``Flask_SQLAlchemy`` and ``flask-sqlalchemy`` are the same package."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _pep508(requirement: str, scope: DependencyScope, manifest: str) -> Dependency | None:
    match = _PEP508_NAME.match(requirement.split(";", 1)[0])
    if not match:
        return None
    spec = match[3].strip()
    if spec.startswith("@"):  # a direct URL reference: no version to report
        spec = ""
    return Dependency(
        name=normalize_python_name(match[1]),
        ecosystem=Ecosystem.PYPI,
        version=spec.strip("()").strip() or None,
        scope=scope,
        manifest=manifest,
    )


def parse_pyproject(path: str, text: str) -> list[Dependency]:
    data = _toml(text)
    deps: list[Dependency] = []

    def add(requirements: Any, scope: DependencyScope) -> None:
        for item in _strings(requirements):
            if dep := _pep508(item, scope, path):
                deps.append(dep)

    project = _table(data, "project")
    add(project.get("dependencies"), RUNTIME)
    for extra in _table(project, "optional-dependencies").values():
        add(extra, OPTIONAL)
    for group in _table(data, "dependency-groups").values():
        add(group, DEV)

    poetry = _table(_table(data, "tool"), "poetry")
    deps += _poetry(_table(poetry, "dependencies"), RUNTIME, path)
    deps += _poetry(_table(poetry, "dev-dependencies"), DEV, path)
    for group in _table(poetry, "group").values():
        if isinstance(group, Mapping):
            deps += _poetry(_table(group, "dependencies"), DEV, path)
    return deps


def _poetry(table: Mapping[str, Any], scope: DependencyScope, path: str) -> list[Dependency]:
    return [
        Dependency(
            name=normalize_python_name(name),
            ecosystem=Ecosystem.PYPI,
            version=_version_of(spec),
            scope=scope,
            manifest=path,
        )
        for name, spec in table.items()
        if name.lower() != "python"
    ]


def parse_pipfile(path: str, text: str) -> list[Dependency]:
    data = _toml(text)
    return _poetry(_table(data, "packages"), RUNTIME, path) + _poetry(
        _table(data, "dev-packages"), DEV, path
    )


#: A line that is only a URL or a VCS reference, with no package name to read.
_BARE_URL = re.compile(r"^([a-z]+\+)?[a-z]+://", re.IGNORECASE)


def parse_requirements(path: str, text: str) -> list[Dependency]:
    name = PurePosixPath(path).name.lower()
    scope = DEV if any(word in name for word in ("dev", "test", "lint", "doc")) else RUNTIME
    deps = []
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith(("#", "-")) or _BARE_URL.match(line):
            continue
        if dep := _pep508(line, scope, path):
            deps.append(dep)
    return deps


# ---------------------------------------------------------------- JavaScript

_NPM_SECTIONS = (
    ("dependencies", RUNTIME),
    ("devDependencies", DEV),
    ("optionalDependencies", OPTIONAL),
    ("peerDependencies", PEER),
)


def parse_package_json(path: str, text: str) -> list[Dependency]:
    data = _json(text)
    return [
        Dependency(
            name=name,
            ecosystem=Ecosystem.NPM,
            version=_version_of(spec),
            scope=scope,
            manifest=path,
        )
        for section, scope in _NPM_SECTIONS
        for name, spec in _table(data, section).items()
    ]


# ---------------------------------------------------------------- Ruby

_GEM = re.compile(r"""^\s*gem\s*\(?\s*["']([^"']+)["'](.*)$""")
_GEM_VERSION = re.compile(r"""^\s*,\s*["']([~<>=!]*\s*[0-9][^"']*)["']""")
_GROUP = re.compile(r"^\s*group\b(.*)\bdo\s*(\|.*\|)?\s*$")
_BLOCK_START = re.compile(r"(\bdo\s*(\|.*\|)?\s*$)|^\s*(if|unless|case|begin|platforms)\b")
_BLOCK_END = re.compile(r"^\s*end\b")
_DEV_GROUPS = re.compile(r":(development|test)\b|[\"'](development|test)[\"']")


def parse_gemfile(path: str, text: str) -> list[Dependency]:
    deps = []
    blocks: list[bool] = []  # one entry per open block: True when it is a dev/test group
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if group := _GROUP.match(line):
            blocks.append(bool(_DEV_GROUPS.search(group[1])))
            continue
        if _BLOCK_END.match(line):
            if blocks:
                blocks.pop()
            continue
        if gem := _GEM.match(line):
            rest = gem[2]
            version = _GEM_VERSION.match(rest)
            dev = any(blocks) or bool(re.search(r"group:\s*\[?[^\]]*:(development|test)", rest))
            deps.append(
                Dependency(
                    name=gem[1],
                    ecosystem=Ecosystem.RUBYGEMS,
                    version=version[1].strip() if version else None,
                    scope=DEV if dev else RUNTIME,
                    manifest=path,
                )
            )
        elif _BLOCK_START.search(line):
            blocks.append(False)
    return deps


#: ``    rails (8.1.4.1)``, ``    nokogiri (1.16.0-x86_64-linux)``: a resolved gem, 4 spaces in.
_LOCKED_GEM = re.compile(r"^    ([^\s(]+) \(([^)\s]+)\)\s*$")


def parse_gemfile_lock(text: str) -> dict[str, tuple[str, int]]:
    """The version every gem resolved to, with its 1-based line (D-072). The platform suffix
    is dropped (``1.16.0-x86_64-linux`` -> ``1.16.0``); the first entry of a gem wins."""
    locked: dict[str, tuple[str, int]] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        if match := _LOCKED_GEM.match(line):
            version = match[2].split("-", 1)[0]
            locked.setdefault(match[1], (version, number))
    return locked


_GEMSPEC_DEPENDENCY = re.compile(
    r"""^\s*\w+\.add_(runtime_|development_)?dependency\s*\(?\s*["']([^"']+)["'](.*)$"""
)
_GEMSPEC_VERSION = re.compile(r"""^\s*,\s*\[?\s*["']([~<>=!]*\s*[0-9][^"']*)["']""")


def parse_gemspec(path: str, text: str) -> list[Dependency]:
    """``spec.add_dependency "railties", ">= 7"``: what a gem needs to run, and
    ``add_development_dependency``, to be developed (D-061)."""
    deps = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if match := _GEMSPEC_DEPENDENCY.match(line):
            version = _GEMSPEC_VERSION.match(match[3])
            deps.append(
                Dependency(
                    name=match[2],
                    ecosystem=Ecosystem.RUBYGEMS,
                    version=version[1].strip() if version else None,
                    scope=DEV if match[1] == "development_" else RUNTIME,
                    manifest=path,
                )
            )
    return deps


# ---------------------------------------------------------------- Go, Rust, PHP

_GO_REQUIRE = re.compile(r"^\s*(?:require\s+)?([^\s()]+)\s+(v[^\s]+)\s*(//.*)?$")


def parse_go_mod(path: str, text: str) -> list[Dependency]:
    """Direct requirements only: ``// indirect`` ones are transitive and come from go.sum."""
    deps = []
    in_block = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("require ("):
            in_block = True
            continue
        if in_block and line == ")":
            in_block = False
            continue
        if not (in_block or line.startswith("require ")):
            continue
        match = _GO_REQUIRE.match(line)
        if match and "indirect" not in (match[3] or ""):
            deps.append(
                Dependency(
                    name=match[1],
                    ecosystem=Ecosystem.GO,
                    version=match[2],
                    scope=RUNTIME,
                    manifest=path,
                )
            )
    return deps


def parse_cargo_toml(path: str, text: str) -> list[Dependency]:
    data = _toml(text)
    sections = (
        ("dependencies", RUNTIME),
        ("dev-dependencies", DEV),
        ("build-dependencies", DEV),
    )
    return [
        Dependency(
            name=name,
            ecosystem=Ecosystem.CRATES_IO,
            version=_version_of(spec),
            scope=scope,
            manifest=path,
        )
        for section, scope in sections
        for name, spec in _table(data, section).items()
    ]


def parse_composer_json(path: str, text: str) -> list[Dependency]:
    data = _json(text)
    return [
        Dependency(
            name=name,
            ecosystem=Ecosystem.PACKAGIST,
            version=_version_of(spec),
            scope=scope,
            manifest=path,
        )
        for section, scope in (("require", RUNTIME), ("require-dev", DEV))
        for name, spec in _table(data, section).items()
        if "/" in name  # skips "php" and "ext-*" platform requirements
    ]


# ---------------------------------------------------------------- helpers

_BY_NAME: dict[str, Parser] = {
    "pyproject.toml": parse_pyproject,
    "Pipfile": parse_pipfile,
    "package.json": parse_package_json,
    "Gemfile": parse_gemfile,
    "go.mod": parse_go_mod,
    "Cargo.toml": parse_cargo_toml,
    "composer.json": parse_composer_json,
}


def _toml(text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ManifestError(str(error)) from None


def _json(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ManifestError(str(error)) from None
    if not isinstance(data, dict):
        raise ManifestError("the top level is not an object")
    return data


def _table(data: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = data.get(key)
    return value if isinstance(value, Mapping) else {}


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, list):
        yield from (item for item in value if isinstance(item, str))


def _version_of(spec: Any) -> str | None:
    """``"^1.2"`` or ``{version = "1.2", features = [...]}`` -> the version, if any."""
    if isinstance(spec, Mapping):
        spec = spec.get("version")
    if isinstance(spec, str) and spec.strip() and spec.strip() != "*":
        return spec.strip()
    return None
