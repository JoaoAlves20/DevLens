"""A summary in GitHub-flavored Markdown (D-101): short enough for a pull request comment."""

from __future__ import annotations

import re
from collections import Counter
from typing import TYPE_CHECKING

from devlens.report import (
    CheckStatus,
    Finding,
    HistoryStatus,
    Location,
    Report,
    Severity,
    Source,
)
from devlens.reports.common import (
    AREA_LABELS,
    by_severity,
    display_name,
    file_url,
    place,
    plural,
    web_url,
)
from devlens.rules import rule

if TYPE_CHECKING:
    # Only a type: devlens.compare uses this package.
    from devlens.compare import Comparison

TOP_FINDINGS = 10
#: A message can list many packages or files: a comment on GitHub has at most 65,536 characters.
MAX_MESSAGE = 300
_ICONS = {
    Severity.CRITICAL: "🔴",
    Severity.HIGH: "🟠",
    Severity.MEDIUM: "🟡",
    Severity.LOW: "🔵",
    Severity.INFO: "⚪",
}
_CONTROL = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]+")
_SPECIAL = re.compile(r"([\\`*_{}\[\]()#!|~<>&$])")


def render_markdown(report: Report) -> str:
    name = _escape(display_name(report.source))
    url = web_url(report.source)
    commit = f" at `{report.source.commit[:12]}`" if report.source.commit else ""
    lines = [
        f"## DevLens: {f'[{name}]({url})' if url else name}{commit}",
        "",
        *_health(report),
        *_numbers(report),
        *_findings(report),
        f"<sub>DevLens {report.tool.version} · {report.generated_at:%Y-%m-%d %H:%M} UTC</sub>",
    ]
    return "\n".join(lines) + "\n"


def _health(report: Report) -> list[str]:
    health = report.health
    if health is None:
        return []
    if health.score is None or health.grade is None:
        lines = ["### Health score: not available", ""]
    else:
        partial = " · partial" if health.partial else ""
        lines = [f"### Health score: {health.score}/100 ({health.grade.value}){partial}", ""]
    if health.partial:
        missing = ", ".join(AREA_LABELS[a.id].lower() for a in health.areas if a.score is None)
        lines += [f"Not measured: {missing}. The other areas make up the score.", ""]
    lines += ["| Area | Score | Weight | |", "|---|---:|---:|---|"]
    lines += [
        f"| {AREA_LABELS[a.id]} | {'-' if a.score is None else a.score} | {a.weight}% "
        f"| {_escape(a.detail)} |"
        for a in health.areas
    ]
    return [*lines, ""]


def _numbers(report: Report) -> list[str]:
    rows = [("Files", f"{report.totals.files:,}")]
    if report.structure:
        language = report.structure.main_language
        code = f"{report.structure.lines.code:,}"
        rows.append(("Lines of code", f"{code} (mostly {_escape(language)})" if language else code))
    if report.architecture and report.architecture.files:
        rows.append(("Import cycles", f"{len(report.architecture.cycles):,}"))
    if report.duplication and report.duplication.compared_lines:
        rows.append(("Repeated code", f"{report.duplication.ratio:.1%}"))
    dependencies = report.dependencies
    if dependencies and dependencies.packages:
        checked = dependencies.vulnerabilities.status in (
            CheckStatus.COMPLETE,
            CheckStatus.PARTIAL,
        )
        vulnerable = sum(bool(p.vulnerabilities) for p in dependencies.packages)
        found = f"{vulnerable:,} of {len(dependencies.packages):,}" if checked else "not checked"
        rows.append(("Vulnerable packages", found))
    history = report.history
    if history and history.status is not HistoryStatus.FAILED:
        since = f" since {history.since:%Y-%m-%d}" if history.since else ""
        authors = plural(history.authors, "author")
        rows.append(("Commits", f"{history.commits:,} by {authors}{since}"))
    return ["| | |", "|---|---|", *(f"| {label} | {value} |" for label, value in rows), ""]


def _findings(report: Report) -> list[str]:
    if not report.findings:
        return ["### Findings", "", "None.", ""]
    counts = Counter(f.severity for f in report.findings)
    summary = " · ".join(
        f"{_ICONS[s]} {counts[s]:,} {s.value}" for s in reversed(Severity) if counts[s]
    )
    findings = by_severity(report.findings)
    lines = [f"### Findings ({len(findings):,})", "", summary, ""]
    lines += ["| | Finding | Where |", "|---|---|---|"]
    lines += [_row(f, report.source) for f in findings[:TOP_FINDINGS]]
    hidden = len(findings) - TOP_FINDINGS
    if hidden > 0:
        lines += ["", f"{hidden:,} more, less severe or later in the list, are not shown here."]
    return [*lines, ""]


def _row(finding: Finding, source: Source) -> str:
    message = finding.message
    if len(message) > MAX_MESSAGE:
        message = message[: MAX_MESSAGE - 3] + "..."
    where = _link(finding.location, source) if finding.location else ""
    title = f"**{_escape(rule(finding.rule_id).title)}**"
    return (
        f"| {_ICONS[finding.severity]} {finding.severity.value} "
        f"| {title}: {_escape(message)} | {where} |"
    )


def _link(location: Location, source: Source) -> str:
    text = _code(place(location))
    url = file_url(source, location)
    # ``quote`` leaves parentheses out of its safe characters: the address cannot end early.
    return f"[{text}]({url})" if url else text


def _escape(text: str) -> str:
    """Text that stays text: no formatting, HTML, links, mentions (``@types/node`` would notify
    somebody on GitHub) or references to issues."""
    text = _SPECIAL.sub(_character, _CONTROL.sub(" ", text))
    text = text.replace("@", "@&#8203;").replace("://", ":&#8203;//")
    return re.sub(r"(?i)\bwww\.", "www&#8203;.", text)


def _character(match: re.Match[str]) -> str:
    # As a character reference, ``#`` cannot start a reference to an issue (``#12``).
    entities = {"<": "&lt;", ">": "&gt;", "&": "&amp;", "|": "&#124;", "#": "#&#8203;"}
    return entities.get(match[1], "\\" + match[1])


def _code(text: str) -> str:
    """A code span inside a table, where even there ``|`` needs a backslash."""
    text = _CONTROL.sub(" ", text).replace("|", "\\|")
    runs = [len(run) for run in re.findall(r"`+", text)]
    fence = "`" * (max(runs, default=0) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def render_comparison(comparison: Comparison) -> str:
    """What changed between two analyses (D-129): the comment of the GitHub Action."""
    base, head = comparison.base, comparison.head
    name = _escape(display_name(head.source))
    url = web_url(head.source)
    lines = [
        f"## DevLens: {f'[{name}]({url})' if url else name}",
        "",
        *_score_change(comparison),
        *_area_changes(comparison),
        *_new_findings(comparison),
        _resolved(comparison),
        "",
        f"<sub>DevLens {head.tool.version} · {_commit(base)} → {_commit(head)}</sub>",
    ]
    return "\n".join(lines) + "\n"


def _commit(report: Report) -> str:
    return f"`{report.source.commit[:7]}`" if report.source.commit else "working tree"


def _signed(value: int) -> str:
    # A minus sign, not a hyphen: it lines up with the plus in the table.
    return f"+{value}" if value > 0 else f"\u2212{-value}" if value < 0 else "±0"


def _score_change(comparison: Comparison) -> list[str]:
    before, after = comparison.before, comparison.after
    grade = comparison.head.health.grade if comparison.head.health else None
    if after is None:
        return ["### Health score: not available", ""]
    shown = f"{after}/100" + (f" ({grade.value})" if grade else "")
    if before is None:
        return [f"### Health score: {shown}", "", "The base has no score to compare with.", ""]
    if comparison.change is None:
        return [
            f"### Health score: {before} → {shown}",
            "",
            "The two analyses did not measure the same areas, so the scores are not compared.",
            "",
        ]
    arrow = "🟢" if comparison.change > 0 else "🔴" if comparison.change < 0 else "⚪"
    return [f"### Health score: {before} → {shown}, {arrow} {_signed(comparison.change)}", ""]


def _area_changes(comparison: Comparison) -> list[str]:
    if not comparison.areas:
        return []
    lines = ["| Area | Before | After | Change |", "|---|---:|---:|---:|"]
    for area in comparison.areas:
        before = "-" if area.before is None else str(area.before)
        after = "-" if area.after is None else str(area.after)
        change = "" if area.change is None else _signed(area.change)
        lines.append(f"| {AREA_LABELS[area.id]} | {before} | {after} | {change} |")
    return [*lines, ""]


def _new_findings(comparison: Comparison) -> list[str]:
    new = comparison.new
    if not new:
        return ["### New findings", "", "None: this change adds no findings.", ""]
    counts = Counter(f.severity for f in new)
    summary = " · ".join(
        f"{_ICONS[s]} {counts[s]:,} {s.value}" for s in reversed(Severity) if counts[s]
    )
    lines = [f"### New findings ({len(new):,})", "", summary, ""]
    lines += ["| | Finding | Where |", "|---|---|---|"]
    lines += [_row(f, comparison.head.source) for f in new[:TOP_FINDINGS]]
    hidden = len(new) - TOP_FINDINGS
    if hidden > 0:
        lines += ["", f"{hidden:,} more, less severe, are in the full report."]
    return [*lines, ""]


def _resolved(comparison: Comparison) -> str:
    count = len(comparison.resolved)
    if not count:
        return "No finding was resolved."
    return f"✅ {plural(count, 'finding')} resolved."
