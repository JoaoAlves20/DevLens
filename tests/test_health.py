from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from devlens.analyze import DEFAULT_LIMITS, analyze
from devlens.health import WEIGHTS, grade_of, measure_health
from devlens.report import (
    Architecture,
    Check,
    CheckStatus,
    DependencyAnalysis,
    Duplication,
    Ecosystem,
    FileMetrics,
    Finding,
    Graph,
    Health,
    HealthArea,
    History,
    HistoryStatus,
    HygieneCheck,
    HygieneId,
    HygieneStatus,
    LanguageStats,
    LanguageType,
    LineCounts,
    Location,
    Package,
    Report,
    Severity,
    Source,
    Structure,
    ToolInfo,
    Totals,
    UncheckedDependency,
    UncheckedReason,
    Vulnerability,
)

COMPLETE = Check(status=CheckStatus.COMPLETE)
HYGIENE: tuple[HygieneId, ...] = (
    "readme",
    "license",
    "tests",
    "ci",
    "lockfile",
    "docs",
    "changelog",
    "contributing",
)


def package(name: str, *severities: Severity, direct: bool = True) -> Package:
    return Package(
        name=name,
        ecosystem=Ecosystem.NPM,
        version="1.0.0",
        direct=direct,
        locations=[Location(path="package-lock.json", line=1)],
        vulnerabilities=[Vulnerability(id=f"GHSA-{s.value}", severity=s) for s in severities],
    )


def dependencies(
    *packages: Package, status: CheckStatus = CheckStatus.COMPLETE, unchecked: int = 0
) -> DependencyAnalysis:
    return DependencyAnalysis(
        vulnerabilities=Check(status=status),
        registries=COMPLETE,
        packages=list(packages),
        unchecked=[
            UncheckedDependency(
                name=f"p{i}",
                ecosystem=Ecosystem.GO,
                manifest="go.mod",
                reason=UncheckedReason.UNSUPPORTED_ECOSYSTEM,
            )
            for i in range(unchecked)
        ],
    )


def finding(rule_id: str, severity: Severity) -> Finding:
    return Finding(rule_id=rule_id, severity=severity, message="m")


def make_report(
    *findings: Finding,
    code_lines: int = 10_000,
    duplicated: int = 0,
    missing: tuple[str, ...] = (),
    packages: DependencyAnalysis | None = None,
    supported: bool = True,
) -> Report:
    """A healthy project of ``code_lines`` lines, plus what the test asks for."""
    lines = LineCounts(code=code_lines, comment=0, blank=0)
    data = LineCounts(code=90_000, comment=0, blank=0)
    metrics = FileMetrics(
        path="a.py",
        fan_in=0,
        fan_out=0,
        instability=None,
        functions=0,
        complexity=0,
        max_complexity=0,
        dependents=0,
        depth=0,
    )
    return Report(
        tool=ToolInfo(version="0"),
        generated_at=datetime(2026, 12, 21, tzinfo=UTC),
        source=Source(kind="local", location="/work/project"),
        limits=DEFAULT_LIMITS,
        totals=Totals(files=1, bytes=1, skipped=0),
        files=[],
        skipped=[],
        structure=Structure(
            lines=lines,
            main_language="Python",
            languages=[
                LanguageStats(name="Python", type=LanguageType.PROGRAMMING, files=1, lines=lines),
                LanguageStats(name="JSON", type=LanguageType.DATA, files=1, lines=data),
            ],
            directories=[],
            largest_files=[],
            hygiene=[
                HygieneCheck(
                    id=item,
                    status=HygieneStatus.MISSING if item in missing else HygieneStatus.PRESENT,
                )
                for item in HYGIENE
            ],
        ),
        graph=Graph(nodes=["a.py"] if supported else [], edges=[], external=[]),
        architecture=Architecture(files=[metrics] if supported else [], folders=[], cycles=[]),
        duplication=Duplication(
            compared_lines=10_000 if supported else 0,
            duplicated_lines=duplicated,
            ratio=duplicated / 10_000,
            clones=[],
        ),
        dependencies=packages or dependencies(package("ok")),
        findings=list(findings),
    )


def area(health: Health, name: str) -> HealthArea:
    return next(a for a in health.areas if a.id == name)


def test_a_project_without_problems_has_the_whole_score() -> None:
    health = measure_health(make_report())

    assert (health.score, health.grade, health.partial) == (100, "A", False)
    assert [a.score for a in health.areas] == [100] * 5


def test_the_weights_are_percentages() -> None:
    assert sum(WEIGHTS.values()) == 100


def test_findings_cost_by_severity_and_size_of_the_code() -> None:
    cycles = [finding("architecture.cycle", Severity.MEDIUM)] * 5

    small = measure_health(make_report(*cycles, code_lines=10_000))
    large = measure_health(make_report(*cycles, code_lines=100_000))

    # 15 points in 10 thousand lines, on a scale of 1.5: 100 / e. Data files do not count.
    assert area(small, "architecture").score == 37
    assert area(large, "architecture").score == 90
    assert area(small, "code").score == 100


def test_a_tiny_project_is_not_punished_for_its_size() -> None:
    low = finding("structure.large-file", Severity.LOW)

    assert (
        area(measure_health(make_report(low, code_lines=10)), "code").score
        == area(measure_health(make_report(low, code_lines=1000)), "code").score
        == 67
    )


def test_hygiene_and_configuration_findings_do_not_count_as_code() -> None:
    health = measure_health(
        make_report(
            finding("structure.missing-license", Severity.LOW),
            finding("config.invalid", Severity.LOW),
        )
    )

    assert area(health, "code").score == 100


def test_each_percent_repeated_costs_four_points() -> None:
    assert area(measure_health(make_report(duplicated=500)), "duplication").score == 80
    assert area(measure_health(make_report(duplicated=5_000)), "duplication").score == 0


def test_a_package_costs_by_its_worst_vulnerability() -> None:
    analysis = dependencies(
        package("direct", Severity.HIGH, Severity.LOW),
        package("transitive", Severity.CRITICAL, direct=False),
        package("ok"),
    )
    outdated = finding("deps.outdated", Severity.LOW)

    result = area(measure_health(make_report(outdated, packages=analysis)), "dependencies")

    assert result.score == 100 - 10 - 20 / 2 - 2
    assert result.detail == "2 of 3 packages vulnerable, 1 manifest with outdated packages"


def test_hygiene_is_the_weighted_share_of_the_items() -> None:
    result = area(measure_health(make_report(missing=("license", "docs"))), "hygiene")

    assert result.score == 78  # 14 of 18
    assert result.detail == "6 of 8 items; missing: license, docs"


def test_an_area_not_measured_leaves_its_weight_to_the_others() -> None:
    offline = dependencies(package("a"), status=CheckStatus.OFFLINE)

    health = measure_health(make_report(duplicated=2_500, packages=offline))

    assert area(health, "dependencies").score is None
    assert "--offline" in area(health, "dependencies").detail
    assert health.partial
    assert health.score == 80  # (25 + 25 + 10) of 75


@pytest.mark.parametrize(
    ("analysis", "reason"),
    [
        (dependencies(), "no dependency declared"),
        (dependencies(unchecked=2), "no dependency with a known exact version"),
        (dependencies(package("a"), status=CheckStatus.FAILED), "could not be checked"),
    ],
)
def test_dependencies_nobody_checked_are_not_healthy(
    analysis: DependencyAnalysis, reason: str
) -> None:
    result = area(measure_health(make_report(packages=analysis)), "dependencies")

    assert result.score is None
    assert reason in result.detail


def test_incomplete_checks_are_said() -> None:
    partial = dependencies(package("a"), status=CheckStatus.PARTIAL, unchecked=1)
    report = make_report(packages=partial).model_copy(
        update={
            "history": History(
                status=HistoryStatus.FAILED,
                commits=0,
                bot_commits=0,
                authors=0,
                files=[],
                hotspots=[],
            )
        }
    )

    health = measure_health(report)

    assert area(health, "dependencies").detail == (
        "0 of 1 package vulnerable; 1 dependency not checked; the online checks are incomplete"
    )
    assert area(health, "code").detail.endswith("the Git history is incomplete")


def test_hygiene_alone_is_not_a_score() -> None:
    health = measure_health(make_report(supported=False, packages=dependencies()))

    assert (health.score, health.grade, health.partial) == (None, None, True)
    assert area(health, "hygiene").score == 100


@pytest.mark.parametrize(
    ("score", "grade"),
    [(100, "A"), (90, "A"), (89, "B"), (80, "B"), (79, "C"), (65, "C"), (64, "D"), (50, "D"),
     (49, "E"), (0, "E")],
)  # fmt: skip
def test_grades(score: int, grade: str) -> None:
    assert grade_of(score) == grade


def test_analyze_includes_the_score(sample_project: Path) -> None:
    report = analyze(str(sample_project), offline=True)

    assert report.health is not None
    assert report.health == measure_health(report)
