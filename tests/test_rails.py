from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from devlens.analyze import analyze
from devlens.rails import _support_finding, analyze_rails
from devlens.report import (
    Dependency,
    DependencyScope,
    Ecosystem,
    FileEntry,
    FileOrigin,
    FileStatus,
    Finding,
    Function,
    LineCounts,
    Location,
    Severity,
    Stack,
)
from devlens.stack.manifests import parse_gemfile_lock

LOCK = """\
GEM
  remote: https://rubygems.org/
  specs:
    actionpack (7.1.3)
      rack (>= 2.2.4)
    nokogiri (1.16.0-x86_64-linux)
      racc (~> 1.4)
    rails (7.1.3)
      actionpack (= 7.1.3)

DEPENDENCIES
  rails (~> 7.1.0)
"""


def test_parse_gemfile_lock() -> None:
    locked = parse_gemfile_lock(LOCK)

    assert locked["rails"] == ("7.1.3", 8)
    assert locked["nokogiri"] == ("1.16.0", 6)
    # Requirements of a gem (six spaces in) and the DEPENDENCIES section are not versions.
    assert "rack" not in locked
    assert "racc" not in locked


@pytest.mark.parametrize(
    ("version", "today", "severity", "message"),
    [
        ("7.1.3", date(2026, 12, 20), Severity.HIGH, "since 2025-10-01"),
        ("8.0.2", date(2027, 2, 1), Severity.HIGH, "since 2027-01-31"),
        ("8.1.4.1", date(2027, 8, 1), Severity.LOW, "only gets security fixes, until 2027-10-10"),
        ("3.2.22", date(2026, 12, 20), Severity.HIGH, "Rails 3.2 (3.2.22) no longer gets"),
        ("~> 7.2.0", date(2026, 12, 20), Severity.HIGH, "since 2026-08-09"),
    ],
)
def test_support_dates(version: str, today: date, severity: Severity, message: str) -> None:
    finding = _support_finding(version, Location(path="Gemfile.lock"), today)

    assert finding is not None
    assert finding.rule_id == "rails.eol-version"
    assert finding.severity is severity
    assert message in finding.message


@pytest.mark.parametrize(
    ("version", "today"),
    [
        ("8.1.4.1", date(2026, 12, 20)),
        ("8.0.5", date(2026, 12, 20)),
        ("9.0.0", date(2030, 1, 1)),  # newer than the table
        (">= 6", date(2026, 12, 20)),  # says nothing about the version
    ],
)
def test_supported_or_unknown_versions(version: str, today: date) -> None:
    assert _support_finding(version, Location(path="Gemfile"), today) is None


def dep(
    name: str, manifest: str, version: str | None = None, locked: str | None = None
) -> Dependency:
    return Dependency(
        name=name,
        ecosystem=Ecosystem.RUBYGEMS,
        version=version,
        scope=DependencyScope.RUNTIME,
        manifest=manifest,
        locked=locked,
    )


def ruby(path: str, code: int, *complexities: int) -> FileEntry:
    return FileEntry(
        path=path,
        size_bytes=1,
        status=FileStatus.OK,
        language="Ruby",
        lines=LineCounts(code=code, comment=0, blank=0),
        functions=[
            Function(name=f"C#m{i}", line=i + 1, end_line=i + 1, code_lines=1, complexity=c)
            for i, c in enumerate(complexities)
        ],
    )


def rules(findings: list[Finding], prefix: str) -> list[tuple[str, str, str]]:
    return [
        (f.rule_id, f.severity.value, f.location.path if f.location else "")
        for f in findings
        if f.rule_id.startswith(prefix)
    ]


def test_fat_classes_and_complex_actions(tmp_path: Path) -> None:
    files = [
        ruby("app/controllers/small_controller.rb", 50, 1),
        ruby("app/controllers/long_controller.rb", 201, 1),
        ruby("app/controllers/busy_controller.rb", 10, *[1] * 21),
        ruby("app/controllers/huge_controller.rb", 401, 1),
        ruby("app/controllers/concerns/big_concern.rb", 900, 1),
        ruby("app/models/user.rb", 301, 1),
        ruby("app/models/story.rb", 100, *[1] * 61),
        ruby("engines/blog/app/models/post.rb", 301, 1),
        ruby("app/controllers/logic_controller.rb", 10, 10, 11, 20, 21),
        ruby("app/services/heavy.rb", 10, 15),
        ruby("app/models/generated.rb", 999).model_copy(update={"origin": FileOrigin.GENERATED}),
    ]
    stack = Stack(technologies=[], dependencies=[dep("rails", "Gemfile")])

    findings = analyze_rails(tmp_path, files, stack, today=date(2026, 12, 20))

    assert rules(findings, "rails.fat") == [
        ("rails.fat-controller", "low", "app/controllers/long_controller.rb"),
        ("rails.fat-controller", "low", "app/controllers/busy_controller.rb"),
        ("rails.fat-controller", "medium", "app/controllers/huge_controller.rb"),
        ("rails.fat-model", "low", "app/models/user.rb"),
        ("rails.fat-model", "medium", "app/models/story.rb"),
        ("rails.fat-model", "low", "engines/blog/app/models/post.rb"),
    ]
    actions = [f for f in findings if f.rule_id == "rails.complex-action"]
    # Above 10, and up to 20: above that, code.complex-function reports it.
    assert [f.message.split(":")[0] for f in actions] == [
        "C#m1 has a cyclomatic complexity of 11",
        "C#m2 has a cyclomatic complexity of 20",
    ]


def test_nothing_without_rails(tmp_path: Path) -> None:
    files = [ruby("app/models/user.rb", 999)]
    stack = Stack(technologies=[], dependencies=[dep("sinatra", "Gemfile")])

    assert analyze_rails(tmp_path, files, stack) == []
    assert analyze_rails(tmp_path, files, None) == []


def test_end_of_life_version_from_the_lockfile(tmp_path: Path) -> None:
    (tmp_path / "Gemfile").write_text('gem "rails"\ngem "railties"\n', encoding="utf-8")
    (tmp_path / "Gemfile.lock").write_text(LOCK, encoding="utf-8")

    report = analyze(str(tmp_path))

    assert report.stack is not None
    assert {d.name: d.locked for d in report.stack.dependencies} == {
        "rails": "7.1.3",
        "railties": None,
    }
    eol = [f for f in report.findings if f.rule_id == "rails.eol-version"]
    assert len(eol) == 1
    assert eol[0].location == Location(path="Gemfile.lock", line=8)
    assert eol[0].severity is Severity.HIGH


def test_end_of_life_version_from_a_pinned_gemfile(tmp_path: Path) -> None:
    stack = Stack(
        technologies=[],
        dependencies=[dep("rails", "admin/Gemfile", version="~> 6.1.7")],
    )

    findings = analyze_rails(tmp_path, [], stack, today=date(2026, 12, 20))

    assert [(f.message, f.location) for f in findings] == [
        (
            "Rails 6.1 (~> 6.1.7) no longer gets security fixes (since 2024-10-01)",
            Location(path="admin/Gemfile"),
        )
    ]


def test_the_minimal_rails_layers(tmp_path: Path) -> None:
    (tmp_path / "Gemfile").write_text('gem "rails"\n', encoding="utf-8")
    for path, text in {
        "app/controllers/users_controller.rb": "class UsersController\n  def x = User\nend\n",
        "app/helpers/dates_helper.rb": "module DatesHelper\nend\n",
        "app/models/user.rb": "class User\n  include DatesHelper\n  def j = WelcomeJob\nend\n",
        "app/jobs/welcome_job.rb": "class WelcomeJob\nend\n",
    }.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")

    report = analyze(str(tmp_path))

    assert report.configuration is not None
    assert report.configuration.layers_from == "rails"
    violations = [f for f in report.findings if f.rule_id == "architecture.layer-violation"]
    # Models may call jobs, never helpers.
    assert [f.message for f in violations] == [
        "app/models/user.rb (models) imports app/helpers/dates_helper.rb (presentation), "
        "a layer above it"
    ]
