"""Day 18: what changed between two analyses of the same project (D-128, D-129).

``devlens compare base.json head.json`` uses it, and so does the GitHub Action: the base is the
commit a pull request starts from, the head its last commit.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field

from devlens.report import Finding, HealthAreaId, Report, Severity
from devlens.reports.common import by_severity

_ORDER = list(Severity)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


@dataclass(frozen=True)
class AreaChange:
    id: HealthAreaId
    before: int | None
    after: int | None

    @property
    def change(self) -> int | None:
        if self.before is None or self.after is None:
            return None
        return self.after - self.before


@dataclass(frozen=True)
class Comparison:
    base: Report
    head: Report
    before: int | None
    after: int | None
    #: ``None`` when a score is missing or the two did not measure the same areas: an analysis
    #: without the vulnerability checks is not worse or better than one with them (D-098).
    change: int | None
    areas: list[AreaChange] = field(default_factory=list)
    #: Findings of the head that the base did not have, most severe first.
    new: list[Finding] = field(default_factory=list)
    #: Findings of the base that the head no longer has, most severe first.
    resolved: list[Finding] = field(default_factory=list)


def key(finding: Finding) -> tuple[str, str, Severity, str]:
    """What makes two findings the same one: rule, file, severity and message, without the line
    and without numbers. Code that only moved is not new, and a function that grew from 21 to 23
    is still the same complex function; one that became more severe counts as new."""
    path = finding.location.path if finding.location else ""
    return finding.rule_id, path, finding.severity, _NUMBER.sub("#", finding.message)


def compare(base: Report, head: Report) -> Comparison:
    before_areas = {a.id: a.score for a in base.health.areas} if base.health else {}
    after_areas = {a.id: a.score for a in head.health.areas} if head.health else {}
    ids = list(dict.fromkeys([*before_areas, *after_areas]))
    areas = [AreaChange(i, before_areas.get(i), after_areas.get(i)) for i in ids]

    before = base.health.score if base.health else None
    after = head.health.score if head.health else None
    measured = {i for i, s in before_areas.items() if s is not None}
    same = measured == {i for i, s in after_areas.items() if s is not None}
    change = after - before if before is not None and after is not None and same else None

    return Comparison(
        base=base,
        head=head,
        before=before,
        after=after,
        change=change,
        areas=areas,
        new=_missing(head.findings, base.findings),
        resolved=_missing(base.findings, head.findings),
    )


def _missing(findings: list[Finding], others: list[Finding]) -> list[Finding]:
    """The findings of ``findings`` that ``others`` does not have, counting repeated ones."""
    left = Counter(key(f) for f in others)
    found = []
    for finding in findings:
        k = key(finding)
        if left[k]:
            left[k] -= 1
        else:
            found.append(finding)
    return by_severity(found)


def at_least(findings: list[Finding], severity: Severity) -> list[Finding]:
    """The findings as severe as ``severity`` or more: what ``--fail-on`` looks at."""
    return [f for f in findings if _ORDER.index(f.severity) >= _ORDER.index(severity)]


def to_json(comparison: Comparison) -> str:
    """The comparison for scripts: scores, areas and the new and resolved findings as in the
    report (``devlens compare -f json``)."""

    def findings(found: list[Finding]) -> list[object]:
        return [f.model_dump(mode="json", exclude_none=True) for f in found]

    data = {
        "base": comparison.base.source.commit,
        "head": comparison.head.source.commit,
        "before": comparison.before,
        "after": comparison.after,
        "change": comparison.change,
        "areas": [
            {"id": a.id, "before": a.before, "after": a.after, "change": a.change}
            for a in comparison.areas
        ],
        "new": findings(comparison.new),
        "resolved": findings(comparison.resolved),
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"
