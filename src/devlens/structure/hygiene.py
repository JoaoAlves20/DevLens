"""Project hygiene: the checklist and a finding for every missing item (D-038).

Everything is decided from file paths alone; no file is read.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import PurePosixPath

from devlens.report import (
    Finding,
    HygieneCheck,
    HygieneId,
    HygieneStatus,
    Location,
    Severity,
)

MAX_EVIDENCE = 5

_ROOT_PREFIXES: dict[HygieneId, tuple[str, ...]] = {
    "readme": ("readme",),
    "license": ("license", "licence", "copying", "unlicense"),
    "changelog": ("changelog", "changes", "history", "news"),
}
_TEST_DIRS = frozenset({"test", "tests", "spec", "specs", "__tests__", "testing"})
_TEST_FILE = re.compile(
    r"(^test_.+\.py$)|(_test\.(py|go|exs?|rb)$)|(_spec\.rb$)|(\.(test|spec)\.[cm]?[jt]sx?$)"
    r"|(Tests?\.(java|kt|cs|swift)$)"
)
_CI_FILES = frozenset(
    {
        ".gitlab-ci.yml",
        ".travis.yml",
        "azure-pipelines.yml",
        "bitbucket-pipelines.yml",
        "Jenkinsfile",
        ".circleci/config.yml",
        ".drone.yml",
        "appveyor.yml",
    }
)
_DOCS_FILES = frozenset({"mkdocs.yml", ".readthedocs.yaml", ".readthedocs.yml"})
#: Package manifest -> the lockfiles that pin it. A lockfile in the same folder or above it
#: counts (workspaces keep a single lockfile at the root).
LOCKFILES_BY_MANIFEST: dict[str, tuple[str, ...]] = {
    "package.json": ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb"),
    "pyproject.toml": ("uv.lock", "poetry.lock", "pdm.lock"),
    "Pipfile": ("Pipfile.lock",),
    "Gemfile": ("Gemfile.lock",),
    "Cargo.toml": ("Cargo.lock",),
    "composer.json": ("composer.lock",),
    "go.mod": ("go.sum",),
}

_SEVERITY: dict[HygieneId, Severity] = {
    "readme": Severity.LOW,
    "license": Severity.LOW,
    "tests": Severity.LOW,
    "ci": Severity.LOW,
    "lockfile": Severity.LOW,
    "docs": Severity.INFO,
    "changelog": Severity.INFO,
    "contributing": Severity.INFO,
}
_MISSING_MESSAGE: dict[HygieneId, str] = {
    "readme": "The repository has no README at its root.",
    "license": "The repository has no license file at its root.",
    "tests": "No tests were found (no test folder and no test files).",
    "ci": "No continuous integration configuration was found.",
    "docs": "The repository has no documentation folder.",
    "changelog": "The repository has no changelog at its root.",
    "contributing": "The repository has no contributing guide.",
}


def check_hygiene(paths: Sequence[str]) -> tuple[list[HygieneCheck], list[Finding]]:
    """``paths``: every file that is not vendored, sorted (lockfiles are generated files)."""
    checks = [
        _root_file(paths, "readme"),
        _root_file(paths, "license"),
        _check("tests", _tests(paths)),
        _check("ci", _ci(paths)),
        _lockfile(paths),
        _check("docs", _docs(paths)),
        _root_file(paths, "changelog"),
        _check("contributing", _contributing(paths)),
    ]
    findings = [
        Finding(
            rule_id=f"structure.missing-{check.id}",
            severity=_SEVERITY[check.id],
            message=_MISSING_MESSAGE[check.id],
        )
        for check in checks
        if check.status is HygieneStatus.MISSING and check.id != "lockfile"
    ]
    findings.extend(_missing_lockfiles(paths))
    return checks, findings


def _check(check_id: HygieneId, evidence: list[str]) -> HygieneCheck:
    status = HygieneStatus.PRESENT if evidence else HygieneStatus.MISSING
    return HygieneCheck(id=check_id, status=status, evidence=evidence[:MAX_EVIDENCE])


def _root_file(paths: Sequence[str], check_id: HygieneId) -> HygieneCheck:
    prefixes = _ROOT_PREFIXES[check_id]
    return _check(check_id, [p for p in paths if "/" not in p and p.lower().startswith(prefixes)])


def _tests(paths: Sequence[str]) -> list[str]:
    folders: list[str] = []
    files: list[str] = []
    for path in paths:
        parts = PurePosixPath(path).parts
        test_dir = next((i for i, part in enumerate(parts[:-1]) if part in _TEST_DIRS), None)
        if test_dir is not None:
            folder = "/".join(parts[: test_dir + 1])
            if folder not in folders:
                folders.append(folder)
        elif _TEST_FILE.search(parts[-1]):
            files.append(path)
    return folders or files


def is_test_path(path: str) -> bool:
    """A file inside a test folder (``tests/``, ``spec/``, ``__tests__/``...) or named as a
    test (``test_x.py``, ``x_spec.rb``, ``x.test.ts``...)."""
    parts = PurePosixPath(path).parts
    return any(part in _TEST_DIRS for part in parts[:-1]) or bool(_TEST_FILE.search(parts[-1]))


def _ci(paths: Sequence[str]) -> list[str]:
    return [
        p
        for p in paths
        if p in _CI_FILES or (p.startswith(".github/workflows/") and p.endswith((".yml", ".yaml")))
    ]


def _docs(paths: Sequence[str]) -> list[str]:
    folders = sorted({p.split("/", 1)[0] for p in paths if p.startswith(("docs/", "doc/"))})
    return folders + [p for p in paths if p in _DOCS_FILES]


def _contributing(paths: Sequence[str]) -> list[str]:
    return [
        p
        for p in paths
        if p.lower().removeprefix(".github/").removeprefix("docs/").startswith("contributing")
        and p.count("/") <= 1
    ]


def _manifests(paths: Sequence[str]) -> list[str]:
    return [p for p in paths if PurePosixPath(p).name in LOCKFILES_BY_MANIFEST]


def _lock_for(manifest: str, present: frozenset[str]) -> str | None:
    """The lockfile pinning ``manifest``, looked up in its folder and every folder above."""
    folder = PurePosixPath(manifest).parent
    names = LOCKFILES_BY_MANIFEST[PurePosixPath(manifest).name]
    for directory in (folder, *folder.parents):
        for name in names:
            candidate = (directory / name).as_posix().removeprefix("./")
            if candidate in present:
                return candidate
    return None


def _lockfile(paths: Sequence[str]) -> HygieneCheck:
    manifests = _manifests(paths)
    if not manifests:
        return HygieneCheck(id="lockfile", status=HygieneStatus.NOT_APPLICABLE)
    present = frozenset(paths)
    locks = [lock for m in manifests if (lock := _lock_for(m, present))]
    unique = list(dict.fromkeys(locks))
    status = HygieneStatus.PRESENT if len(locks) == len(manifests) else HygieneStatus.MISSING
    return HygieneCheck(id="lockfile", status=status, evidence=unique[:MAX_EVIDENCE])


def _missing_lockfiles(paths: Sequence[str]) -> list[Finding]:
    present = frozenset(paths)
    findings = []
    for manifest in _manifests(paths):
        if _lock_for(manifest, present) is None:
            expected = " or ".join(LOCKFILES_BY_MANIFEST[PurePosixPath(manifest).name])
            findings.append(
                Finding(
                    rule_id="structure.missing-lockfile",
                    severity=Severity.LOW,
                    message=f"{manifest} has no lockfile ({expected}).",
                    location=Location(path=manifest),
                )
            )
    return findings
