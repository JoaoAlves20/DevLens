from __future__ import annotations

from devlens.report import HygieneCheck, HygieneStatus, Severity
from devlens.structure.hygiene import check_hygiene


def by_id(checks: list[HygieneCheck]) -> dict[str, HygieneCheck]:
    return {check.id: check for check in checks}


def test_complete_project() -> None:
    paths = sorted(
        [
            "README.md",
            "LICENSE",
            "CHANGELOG.md",
            ".github/CONTRIBUTING.md",
            ".github/workflows/ci.yml",
            "docs/index.md",
            "package.json",
            "package-lock.json",
            "src/index.js",
            "tests/index.test.js",
        ]
    )

    checks, findings = check_hygiene(paths)

    assert all(c.status is HygieneStatus.PRESENT for c in checks), checks
    assert findings == []
    result = by_id(checks)
    assert result["tests"].evidence == ["tests"]
    assert result["ci"].evidence == [".github/workflows/ci.yml"]
    assert result["contributing"].evidence == [".github/CONTRIBUTING.md"]


def test_empty_project() -> None:
    checks, findings = check_hygiene([])

    result = by_id(checks)
    assert result["lockfile"].status is HygieneStatus.NOT_APPLICABLE
    assert {c.id for c in checks if c.status is HygieneStatus.MISSING} == {
        "readme",
        "license",
        "tests",
        "ci",
        "docs",
        "changelog",
        "contributing",
    }
    severities = {f.rule_id: f.severity for f in findings}
    assert severities["structure.missing-tests"] is Severity.LOW
    assert severities["structure.missing-changelog"] is Severity.INFO
    assert "structure.missing-lockfile" not in severities


def test_test_files_without_a_test_folder() -> None:
    paths = ["app/models/user_spec.rb", "pkg/server_test.go", "src/test_app.py", "src/app.py"]

    checks, _ = check_hygiene(paths)

    assert by_id(checks)["tests"].evidence == [
        "app/models/user_spec.rb",
        "pkg/server_test.go",
        "src/test_app.py",
    ]


def test_root_files_must_be_at_the_root() -> None:
    checks, _ = check_hygiene(["docs/README.md", "pkg/LICENSE"])

    assert by_id(checks)["readme"].status is HygieneStatus.MISSING
    assert by_id(checks)["license"].status is HygieneStatus.MISSING


def test_lockfile_is_looked_up_in_parent_folders() -> None:
    paths = ["package.json", "packages/web/package.json", "pnpm-lock.yaml"]

    checks, findings = check_hygiene(paths)

    lockfile = by_id(checks)["lockfile"]
    assert lockfile.status is HygieneStatus.PRESENT
    assert lockfile.evidence == ["pnpm-lock.yaml"]
    assert not [f for f in findings if f.rule_id == "structure.missing-lockfile"]


def test_missing_lockfile_points_at_the_manifest() -> None:
    paths = ["Gemfile", "Gemfile.lock", "tools/pyproject.toml"]

    checks, findings = check_hygiene(paths)

    assert by_id(checks)["lockfile"].status is HygieneStatus.MISSING
    missing = [f for f in findings if f.rule_id == "structure.missing-lockfile"]
    assert len(missing) == 1
    assert missing[0].location is not None
    assert missing[0].location.path == "tools/pyproject.toml"
    assert "uv.lock" in missing[0].message


def test_evidence_is_capped() -> None:
    paths = [f".github/workflows/w{i}.yml" for i in range(8)]

    checks, _ = check_hygiene(paths)

    assert len(by_id(checks)["ci"].evidence) == 5
