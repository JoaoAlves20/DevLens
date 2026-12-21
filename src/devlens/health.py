"""Day 13: the health score (D-096 - D-099).

Five areas get their own score from 0 to 100, and the health score is their weighted mean. An
area that could not be measured is left out and its weight goes to the others: the report says
so, because "not measured" is not the same as "healthy".

Everything here is computed from the rest of the report, so anybody can redo the math with the
JSON at hand. The constants below are the whole formula; docs/health-score.md explains them.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from devlens.report import (
    CheckStatus,
    Grade,
    Health,
    HealthArea,
    HealthAreaId,
    HistoryStatus,
    HygieneStatus,
    LanguageType,
    Report,
    Severity,
)

#: D-097: what each area is worth, in percent.
WEIGHTS: dict[HealthAreaId, int] = {
    "architecture": 25,
    "code": 25,
    "dependencies": 25,
    "duplication": 15,
    "hygiene": 10,
}

#: The lowest score of each grade (D-099).
GRADES = ((90, Grade.A), (80, Grade.B), (65, Grade.C), (50, Grade.D), (0, Grade.E))

#: What one finding costs in the architecture and code areas.
POINTS = {
    Severity.INFO: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 3,
    Severity.HIGH: 8,
    Severity.CRITICAL: 20,
}
#: Points per thousand lines of code that bring an area down to 37 (100 / e).
ARCHITECTURE_SCALE = 1.5
CODE_SCALE = 2.5
ARCHITECTURE_RULES = ("architecture.", "rails.eol-")
CODE_RULES = ("code.", "structure.large-file", "history.", "rails.fat-", "rails.complex-")

#: Score lost for each percent of the code that is repeated.
DUPLICATION_COST = 4

#: What one vulnerable package costs, by its worst vulnerability; half when it is transitive.
VULNERABLE_COST = {
    Severity.INFO: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 4,
    Severity.HIGH: 10,
    Severity.CRITICAL: 20,
}
TRANSITIVE_SHARE = 0.5
#: What each ``deps.outdated`` finding (one per lockfile or manifest) costs.
OUTDATED_COST = 2

#: The hygiene items that matter less; every other one weighs :data:`HYGIENE_WEIGHT`.
LIGHT_HYGIENE = frozenset({"docs", "changelog", "contributing"})
HYGIENE_WEIGHT = 3


def measure_health(report: Report) -> Health:
    """The score of a finished report; its ``health`` field is not read."""
    measures: dict[HealthAreaId, Callable[[Report], tuple[float | None, str]]] = {
        "architecture": _architecture,
        "code": _code,
        "dependencies": _dependencies,
        "duplication": _duplication,
        "hygiene": _hygiene,
    }
    areas = []
    for area, measure in measures.items():
        score, detail = measure(report)
        areas.append(
            HealthArea(
                id=area,
                weight=WEIGHTS[area],
                score=None if score is None else _round(min(100.0, max(0.0, score))),
                detail=detail,
            )
        )
    measured = [(a.weight, a.score) for a in areas if a.score is not None]
    # Hygiene looks at which files exist: alone, it says nothing about the health of the code.
    if not any(a.score is not None for a in areas if a.id != "hygiene"):
        return Health(score=None, grade=None, partial=True, areas=areas)
    # From the rounded scores, so that the numbers in the report add up.
    score = _round(sum(w * s for w, s in measured) / sum(w for w, _ in measured))
    return Health(
        score=score, grade=grade_of(score), partial=len(measured) < len(areas), areas=areas
    )


def grade_of(score: int) -> Grade:
    return next(grade for lowest, grade in GRADES if score >= lowest)


def _architecture(report: Report) -> tuple[float | None, str]:
    if report.architecture is None or not report.architecture.files:
        return None, "no file in a supported language"
    return _density(report, ARCHITECTURE_RULES, ARCHITECTURE_SCALE)


def _code(report: Report) -> tuple[float | None, str]:
    if report.graph is None or not report.graph.nodes:
        return None, "no file in a supported language"
    score, detail = _density(report, CODE_RULES, CODE_SCALE)
    if report.history is None:
        detail += "; without the Git history"
    elif report.history.status is not HistoryStatus.COMPLETE:
        detail += "; the Git history is incomplete"
    return score, detail


def _density(report: Report, rules: tuple[str, ...], scale: float) -> tuple[float, str]:
    """Findings weighed by severity against the size of the code."""
    findings = [f for f in report.findings if f.rule_id.startswith(rules)]
    points = sum(POINTS[f.severity] for f in findings)
    languages = report.structure.languages if report.structure else []
    lines = sum(
        s.lines.code for s in languages if s.type in (LanguageType.PROGRAMMING, LanguageType.MARKUP)
    )
    # A small project is not punished for its size: everything below 1,000 lines counts as 1,000.
    score = 100 * math.exp(-points / max(1.0, lines / 1000) / scale)
    found = (
        f"{_plural(len(findings), 'finding')} worth {_plural(points, 'point')}"
        if findings
        else "no findings"
    )
    return score, f"{found} in {lines:,} lines of program and markup code"


def _duplication(report: Report) -> tuple[float | None, str]:
    duplication = report.duplication
    if duplication is None or not duplication.compared_lines:
        return None, "no code to compare in a supported language"
    ratio = duplication.duplicated_lines / duplication.compared_lines
    return 100 - DUPLICATION_COST * 100 * ratio, f"{ratio:.1%} of the code is repeated"


def _dependencies(report: Report) -> tuple[float | None, str]:
    analysis = report.dependencies
    if analysis is None or not (analysis.packages or analysis.unchecked):
        return None, "no dependency declared"
    if not analysis.packages:
        return None, "no dependency with a known exact version"
    status = analysis.vulnerabilities.status
    if status is CheckStatus.OFFLINE:
        return None, "not checked (--offline)"
    if status is CheckStatus.FAILED:
        return None, "the vulnerabilities could not be checked"
    vulnerable = [p for p in analysis.packages if p.vulnerabilities]
    cost = sum(
        VULNERABLE_COST[p.vulnerabilities[0].severity] * (1 if p.direct else TRANSITIVE_SHARE)
        for p in vulnerable
    )
    outdated = sum(f.rule_id == "deps.outdated" for f in report.findings)
    detail = f"{len(vulnerable):,} of {_plural(len(analysis.packages), 'package')} vulnerable"
    if outdated:
        detail += f", {_plural(outdated, 'manifest')} with outdated packages"
    if analysis.unchecked:
        detail += f"; {_plural(len(analysis.unchecked), 'dependency', 'dependencies')} not checked"
    if {status, analysis.registries.status} != {CheckStatus.COMPLETE}:
        detail += "; the online checks are incomplete"
    return 100 - cost - OUTDATED_COST * outdated, detail


def _hygiene(report: Report) -> tuple[float | None, str]:
    checks = report.structure.hygiene if report.structure else []
    items = [c for c in checks if c.status is not HygieneStatus.NOT_APPLICABLE]
    if not items:
        return None, "not checked"
    weights = {c.id: 1 if c.id in LIGHT_HYGIENE else HYGIENE_WEIGHT for c in items}
    present = [c for c in items if c.status is HygieneStatus.PRESENT]
    missing = [c.id for c in items if c.status is HygieneStatus.MISSING]
    detail = f"{len(present)} of {len(items)} items"
    if missing:
        detail += f"; missing: {', '.join(missing)}"
    return 100 * sum(weights[c.id] for c in present) / sum(weights.values()), detail


def _round(value: float) -> int:
    """Half up: Python's ``round`` turns 88.5 into 88."""
    return math.floor(value + 0.5)


def _plural(count: int, word: str, many: str | None = None) -> str:
    return f"{count:,} {word if count == 1 else many or word + 's'}"
