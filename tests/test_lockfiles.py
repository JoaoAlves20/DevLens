from __future__ import annotations

import json
from pathlib import Path

import pytest

from devlens.report import (
    Dependency,
    DependencyScope,
    Ecosystem,
    FileEntry,
    FileOrigin,
    FileStatus,
)
from devlens.stack.lockfiles import (
    LockedPackage,
    Lockfile,
    Origin,
    find_locked,
    parse_lockfile,
    read_lockfiles,
)


def packages(lock: Lockfile) -> dict[tuple[str, str], tuple[int | None, Origin]]:
    return {(p.name, p.version): (p.line, p.origin) for p in lock.packages}


def version(found: LockedPackage | None) -> str | None:
    return found.version if found else None


def npm(name: str, declared: str | None, manifest: str = "package.json") -> Dependency:
    return Dependency(
        name=name,
        ecosystem=Ecosystem.NPM,
        version=declared,
        scope=DependencyScope.RUNTIME,
        manifest=manifest,
    )


def test_package_lock_v3() -> None:
    text = json.dumps(
        {
            "lockfileVersion": 3,
            "packages": {
                "": {"name": "app", "dependencies": {"a": "^1"}},
                "packages/web": {"name": "web"},
                "node_modules/a": {
                    "version": "1.2.0",
                    "resolved": "https://registry.npmjs.org/a/-/a-1.2.0.tgz",
                },
                "node_modules/a/node_modules/@s/b": {"version": "2.0.0"},
                "packages/web/node_modules/a": {"version": "0.9.0"},
                "node_modules/web": {"resolved": "packages/web", "link": True},
                "node_modules/alias": {"name": "real", "version": "3.0.0"},
                "node_modules/ours": {
                    "version": "1.0.0",
                    "resolved": "https://npm.example.com/ours/-/ours-1.0.0.tgz",
                },
                "node_modules/fork": {
                    "version": "1.0.0",
                    "resolved": "git+ssh://git@github.com/x/fork.git#abc",
                },
            },
        },
        indent=2,
    )
    lock = parse_lockfile("package-lock.json", text)
    found = packages(lock)

    line, origin = found["a", "1.2.0"]
    assert line is not None
    assert text.splitlines()[line - 1].strip() == '"node_modules/a": {'
    assert origin is Origin.REGISTRY
    assert found["@s/b", "2.0.0"][1] is Origin.REGISTRY
    assert found["real", "3.0.0"][1] is Origin.REGISTRY
    assert found["ours", "1.0.0"][1] is Origin.PRIVATE
    assert found["fork", "1.0.0"][1] is Origin.OTHER
    assert found["web", ""][1] is Origin.LOCAL

    assert version(lock.find("", "a", "^1")) == "1.2.0"
    assert version(lock.find("packages/web", "a", "^0.9")) == "0.9.0"
    assert version(lock.find("packages/web", "alias", None)) == "3.0.0"
    # A folder that is not a workspace has nothing to do with this lockfile.
    assert lock.find("examples/demo", "a", "^1") is None


def test_package_lock_v1() -> None:
    lock = parse_lockfile(
        "package-lock.json",
        json.dumps(
            {
                "lockfileVersion": 1,
                "dependencies": {
                    "a": {"version": "1.0.0", "dependencies": {"b": {"version": "2.0.0"}}},
                    "c": {"version": "npm:real@3.0.0"},
                    "d": {"version": "file:../d"},
                },
            }
        ),
    )

    assert set(packages(lock)) == {
        ("a", "1.0.0"),
        ("b", "2.0.0"),
        ("real", "3.0.0"),
        ("d", "file:../d"),
    }
    assert version(lock.find("", "a", None)) == "1.0.0"
    assert lock.find("", "b", None) is None  # nested: not what the manifest gets


YARN = """\
# yarn lockfile v1


"@babel/core@^7.0.0", "@babel/core@^7.1.0":
  version "7.1.0"
  resolved "https://registry.yarnpkg.com/@babel/core/-/core-7.1.0.tgz#abc"
  dependencies:
    version "^1.0.0"

alias@npm:real@^2.0.0:
  version "2.1.0"
  resolved "https://registry.npmjs.org/real/-/real-2.1.0.tgz#abc"

offline@^1.0.0:
  version "1.0.0"
"""


def test_yarn_classic() -> None:
    lock = parse_lockfile("yarn.lock", YARN)

    assert packages(lock) == {
        ("@babel/core", "7.1.0"): (4, Origin.REGISTRY),
        ("real", "2.1.0"): (10, Origin.REGISTRY),
        ("offline", "1.0.0"): (14, Origin.OTHER),
    }
    assert version(lock.find("", "@babel/core", "^7.1.0")) == "7.1.0"
    assert lock.find("", "@babel/core", "^6.0.0") is None
    assert version(lock.find("packages/web", "alias", "npm:real@^2.0.0")) == "2.1.0"


BERRY = """\
__metadata:
  version: 8

"a@npm:^1.0.0, a@npm:^1.1.0":
  version: 1.1.0
  resolution: "a@npm:1.1.0"
  dependencies:
    version: "npm:^3"

? "long@npm:^1.0.0, long@npm:^1.2.0"
:
  version: 1.2.0
  resolution: "long@npm:1.2.0"

"a@patch:a@npm%3A^1.0.0#~/x.patch":
  version: 1.1.0
  resolution: "a@patch:a@npm%3A1.1.0#~/x.patch"

"web@workspace:packages/web":
  version: 0.0.0-use.local
  resolution: "web@workspace:packages/web"

"fork@https://github.com/x/fork.git":
  version: 1.0.0
  resolution: "fork@https://github.com/x/fork.git#commit=abc"
"""


def test_yarn_berry() -> None:
    lock = parse_lockfile("yarn.lock", BERRY)

    assert packages(lock) == {
        ("a", "1.1.0"): (4, Origin.REGISTRY),
        ("long", "1.2.0"): (10, Origin.REGISTRY),
        ("web", "0.0.0-use.local"): (19, Origin.LOCAL),
        ("fork", "1.0.0"): (23, Origin.OTHER),
    }
    assert version(lock.find("", "a", "^1.1.0")) == "1.1.0"
    assert version(lock.find("", "long", "^1.2.0")) == "1.2.0"


PNPM = """\
---
lockfileVersion: '9.0'

importers:

  .:
    packageManagerDependencies:
      pnpm:
        specifier: 1.0.0
        version: 1.0.0

---
lockfileVersion: '9.0'

importers:

  .:
    dependencies:
      '@s/a':
        specifier: ^1.0.0
        version: 1.2.0(react@18.0.0)
      renamed:
        specifier: npm:real@^2
        version: real@2.0.0
  packages/web:
    devDependencies:
      local:
        specifier: workspace:*
        version: link:../local
      hosted:
        specifier: https://codeload.github.com/x/y/tar.gz/abc
        version: https://codeload.github.com/x/y/tar.gz/abc

packages:

  '@s/a@1.2.0':
    resolution: {integrity: sha512-x}

  real@2.0.0:
    resolution: {integrity: sha512-x}

  ours@1.0.0:
    resolution: {integrity: sha512-x, tarball: https://npm.example.com/ours.tgz}

  local@file:packages/local:
    resolution: {directory: packages/local, type: directory}

snapshots:

  '@s/a@1.2.0(react@18.0.0)': {}
"""


def test_pnpm() -> None:
    lock = parse_lockfile("pnpm-lock.yaml", PNPM)

    assert packages(lock) == {
        ("@s/a", "1.2.0"): (36, Origin.REGISTRY),
        ("real", "2.0.0"): (39, Origin.REGISTRY),
        ("ours", "1.0.0"): (42, Origin.PRIVATE),
    }
    assert version(lock.find("", "@s/a", "^1.0.0")) == "1.2.0"
    assert lock.find("", "renamed", None) == LockedPackage("real", "2.0.0", 39)
    local = lock.find("packages/web", "local", "workspace:*")
    assert local is not None
    assert local.origin is Origin.LOCAL
    hosted = lock.find("packages/web", "hosted", None)
    assert hosted is not None
    assert hosted.origin is Origin.OTHER
    assert lock.find("packages/web", "@s/a", None) is None


@pytest.mark.parametrize(
    ("direct", "package"),
    [
        ("  a: 1.0.0_react@18.0.0", "/a/1.0.0_react@18.0.0"),  # lockfile 5
        ("  a:\n    specifier: ^1\n    version: 1.0.0(react@18.0.0)", "/a@1.0.0(react@18.0.0)"),
    ],
)
def test_older_pnpm_lockfiles(direct: str, package: str) -> None:
    text = f"dependencies:\n{direct}\n\npackages:\n\n  {package}:\n    dev: false\n"
    lock = parse_lockfile("pnpm-lock.yaml", text)

    assert set(packages(lock)) == {("a", "1.0.0")}
    assert version(lock.find("", "a", "^1")) == "1.0.0"


UV = """\
version = 1

[[package]]
name = "app"
version = "0.1.0"
source = { editable = "." }

[[package]]
name = "flask"
version = "3.0.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "member"
source = { virtual = "packages/member" }

[[package]]
name = "ours"
version = "1.0.0"
source = { registry = "https://pypi.example.com/simple" }

[[package]]
name = "fork"
version = "1.0.0"
source = { git = "https://github.com/x/fork?rev=abc" }
"""


def test_uv() -> None:
    lock = parse_lockfile("uv.lock", UV)

    assert packages(lock) == {
        ("app", "0.1.0"): (3, Origin.LOCAL),
        ("flask", "3.0.0"): (8, Origin.REGISTRY),
        ("member", ""): (13, Origin.LOCAL),
        ("ours", "1.0.0"): (17, Origin.PRIVATE),
        ("fork", "1.0.0"): (22, Origin.OTHER),
    }
    assert version(lock.find("", "flask", ">=3")) == "3.0.0"
    assert version(lock.find("packages/member", "flask", ">=3")) == "3.0.0"
    assert lock.find("examples/demo", "flask", ">=3") is None


def test_poetry() -> None:
    lock = parse_lockfile(
        "poetry.lock",
        '[[package]]\nname = "Flask"\nversion = "3.0.0"\n\n'
        '[[package]]\nname = "ours"\nversion = "1.0.0"\n[package.source]\n'
        'type = "legacy"\nurl = "https://pypi.example.com/simple"\n\n'
        '[[package]]\nname = "fork"\nversion = "1.0.0"\n[package.source]\n'
        'type = "git"\nurl = "https://github.com/x/fork.git"\n\n'
        '[[package]]\nname = "sub"\nversion = "1.0.0"\n[package.source]\n'
        'type = "directory"\nurl = "sub"\n',
    )

    assert {name: origin for (name, _), (_, origin) in packages(lock).items()} == {
        "flask": Origin.REGISTRY,
        "ours": Origin.PRIVATE,
        "fork": Origin.OTHER,
        "sub": Origin.LOCAL,
    }
    assert version(lock.find("", "flask", "^3")) == "3.0.0"
    assert lock.find("sub", "flask", "^3") is None


def test_gemfile_lock() -> None:
    lock = parse_lockfile(
        "Gemfile.lock",
        "GIT\n  remote: https://github.com/x/fork.git\n  specs:\n    fork (1.0.0)\n\n"
        "PATH\n  remote: .\n  specs:\n    mine (0.1.0)\n\n"
        "GEM\n  remote: https://rubygems.org/\n  specs:\n"
        "    nokogiri (1.16.0)\n      racc (~> 1.4)\n    nokogiri (1.16.0-x86_64-linux)\n\n"
        "GEM\n  remote: https://gems.example.com/\n  specs:\n    ours (2.0.0)\n",
    )

    assert packages(lock) == {
        ("fork", "1.0.0"): (4, Origin.OTHER),
        ("mine", "0.1.0"): (9, Origin.LOCAL),
        ("nokogiri", "1.16.0"): (14, Origin.REGISTRY),
        ("ours", "2.0.0"): (21, Origin.PRIVATE),
    }
    assert version(lock.find("", "nokogiri", None)) == "1.16.0"


def entry(path: str, status: FileStatus = FileStatus.OK) -> FileEntry:
    return FileEntry(path=path, size_bytes=1, status=status, origin=FileOrigin.GENERATED)


def test_lockfiles_that_cannot_be_read_are_reported(tmp_path: Path) -> None:
    (tmp_path / "package-lock.json").write_text("[]", encoding="utf-8")
    (tmp_path / "uv.lock").write_text("nope", encoding="utf-8")
    vendored = entry("vendor/yarn.lock").model_copy(update={"origin": FileOrigin.VENDORED})
    locks, findings = read_lockfiles(
        tmp_path,
        [
            entry("package-lock.json"),
            entry("uv.lock"),
            entry("web/yarn.lock", FileStatus.TOO_LARGE),
            entry("Cargo.lock"),
            vendored,
        ],
    )

    assert locks == []
    assert {f.rule_id for f in findings} == {"deps.unread-lockfile"}
    assert [f.location.path for f in findings if f.location] == [
        "package-lock.json",
        "uv.lock",
        "web/yarn.lock",
    ]
    assert "--max-file-size" in findings[2].message


def test_the_closest_lockfile_that_knows_the_manifest_wins() -> None:
    root = parse_lockfile("yarn.lock", YARN)
    nested = parse_lockfile(
        "web/yarn.lock", YARN.replace("7.1.0", "7.9.9").replace("^7.9.9", "^7.1.0")
    )
    locks = [root, nested]

    found = find_locked(npm("@babel/core", "^7.1.0", "web/package.json"), locks)
    assert found is not None
    assert (found[0].path, found[1].version) == ("web/yarn.lock", "7.9.9")
    found = find_locked(npm("@babel/core", "^7.1.0", "api/package.json"), locks)
    assert found is not None
    assert found[0].path == "yarn.lock"
    assert find_locked(npm("missing", "^1", "web/package.json"), locks) is None


def test_requirements_files_are_not_pinned_by_a_lockfile() -> None:
    dependency = Dependency(
        name="flask",
        ecosystem=Ecosystem.PYPI,
        version=">=3",
        scope=DependencyScope.RUNTIME,
        manifest="requirements.txt",
    )
    assert find_locked(dependency, [parse_lockfile("uv.lock", UV)]) is None
