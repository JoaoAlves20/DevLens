"""One HTML file with everything inside (D-100): it opens without a network or a server.

Every value goes through :func:`_e`, and the page's Content-Security-Policy only lets its own
script run, so a file name such as ``<script>`` stays a file name.
"""

from __future__ import annotations

import base64
import hashlib
import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from html import escape
from importlib.resources import files as package_files

from devlens.health import grade_of
from devlens.report import (
    CheckStatus,
    Finding,
    Grade,
    Health,
    HistoryStatus,
    HygieneStatus,
    LanguageType,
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

TOP = 10
MAX_RELATED = 50
_TONES = {
    Grade.A: "good",
    Grade.B: "good",
    Grade.C: "fair",
    Grade.D: "fair",
    Grade.E: "poor",
}
_RING = 2 * math.pi * 52
#: What no HTML page or UTF-8 file can have.
_UNSAFE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


def render_html(report: Report) -> str:
    style = _asset("report.css")
    script = _asset("report.js")
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = (
        "default-src 'none'; style-src 'unsafe-inline'; "
        f"script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'"
    )
    name = display_name(report.source)
    parts = (
        _header(report, name),
        _score(report.health) if report.health else "",
        _tiles(report),
        _findings(report),
        _panels(report),
        f"<footer>DevLens {_e(report.tool.version)}</footer>",
    )
    body = "\n".join(part for part in parts if part)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{_e(name)} · DevLens</title>
<style>{style}</style>
</head>
<body>
{body}
<script>{script}</script>
</body>
</html>
"""


def _asset(name: str) -> str:
    return package_files("devlens.reports").joinpath(name).read_text(encoding="utf-8")


def _e(text: object) -> str:
    return escape(_UNSAFE.sub("\ufffd", str(text)), quote=True)


def _header(report: Report, name: str) -> str:
    source = report.source
    url = web_url(source)
    title = f'<a href="{_e(url)}">{_e(name)}</a>' if url else _e(name)
    commit = ""
    if source.commit:
        branch = f" ({_e(source.branch)})" if source.branch else ""
        commit = f'<span class="meta">commit {_e(source.commit[:12])}{branch}</span>'
    return (
        f'<header><span class="brand">DEVLENS</span><h1>{title}</h1>{commit}'
        f'<span class="meta">{report.generated_at:%Y-%m-%d %H:%M} UTC</span></header>'
    )


def _tone(score: int | None) -> str:
    return "none" if score is None else _TONES[grade_of(score)]


def _score(health: Health) -> str:
    score = health.score
    arc = ""
    if score:
        arc = (
            '<circle class="value" cx="60" cy="60" r="52" transform="rotate(-90 60 60)" '
            f'stroke-dasharray="{_RING * score / 100:.1f} {_RING:.1f}"/>'
        )
    label = "not available" if score is None else f"{score} of 100"
    grade = f'<div class="grade">Grade {health.grade.value}</div>' if health.grade else ""
    note = ""
    if health.partial:
        missing = ", ".join(AREA_LABELS[a.id].lower() for a in health.areas if a.score is None)
        note = f'<p class="note">Partial score. Not measured: {missing}.</p>'
    areas = "\n".join(
        f'<div class="area {_tone(a.score)}"><span class="name">{AREA_LABELS[a.id]}'
        f'<span class="weight">{a.weight}% of the score</span></span>'
        f'<span class="meter"><i style="--v:{a.score or 0}"></i></span>'
        f'<span class="value">{_number(a.score)}</span>'
        f'<span class="detail">{_e(a.detail)}</span></div>'
        for a in health.areas
    )
    return f"""<div class="grid top"><section class="panel score {_tone(score)}">
<h2>Health score</h2>
<svg class="ring" viewBox="0 0 120 120" role="img" aria-label="Health score: {label}">
<circle class="track" cx="60" cy="60" r="52"/>{arc}
<text class="number" x="60" y="68">{_number(score)}</text>
<text class="of" x="60" y="86">/100</text></svg>
{grade}{note}
</section>
<section class="panel"><h2>Areas</h2>
{areas}
</section></div>"""


def _number(score: int | None) -> str:
    return "-" if score is None else str(score)


def _tiles(report: Report) -> str:
    tiles = [("Files", f"{report.totals.files:,}")]
    if report.structure:
        tiles.append(("Lines of code", f"{report.structure.lines.code:,}"))
    functions = sum(len(f.functions) for f in report.files if f.functions)
    if functions:
        tiles.append(("Functions", f"{functions:,}"))
    if report.architecture and report.architecture.files:
        tiles.append(("Import cycles", f"{len(report.architecture.cycles):,}"))
    if report.duplication and report.duplication.compared_lines:
        tiles.append(("Repeated code", f"{report.duplication.ratio:.1%}"))
    if report.dependencies and report.dependencies.packages:
        tiles.append(("Packages", f"{len(report.dependencies.packages):,}"))
        if report.dependencies.vulnerabilities.status in (
            CheckStatus.COMPLETE,
            CheckStatus.PARTIAL,
        ):
            vulnerable = sum(bool(p.vulnerabilities) for p in report.dependencies.packages)
            tiles.append(("Vulnerable packages", f"{vulnerable:,}"))
    history = report.history
    if history and history.status is not HistoryStatus.FAILED:
        since = f" since {history.since:%Y-%m-%d}" if history.since else ""
        tiles.append((f"Commits{since}", f"{history.commits:,}"))
    items = "".join(
        f'<div class="tile"><b>{_e(value)}</b><span>{_e(label)}</span></div>'
        for label, value in tiles
    )
    return f'<div class="grid tiles">{items}</div>'


def _findings(report: Report) -> str:
    findings = by_severity(report.findings)
    if not findings:
        return '<section class="panel"><h2>Findings</h2><p class="note">None.</p></section>'
    counts = Counter(f.severity for f in findings)
    toggles = "".join(
        f'<label class="toggle"><input type="checkbox" value="{s.value}" checked>'
        f'<span class="badge {s.value}">{s.value} {counts[s]:,}</span></label>'
        for s in reversed(Severity)
        if counts[s]
    )
    rules = Counter(f.rule_id for f in findings)
    options = "".join(
        f'<option value="{_e(r)}">{_e(rule(r).title)} ({n:,})</option>'
        for r, n in sorted(rules.items(), key=lambda item: rule(item[0]).title)
    )
    rows = "\n".join(_finding(f, report.source) for f in findings)
    return f"""<section class="panel" id="findings">
<h2>Findings ({len(findings):,})</h2>
<div class="filters" id="filters" hidden>
<input type="search" id="search" placeholder="Search files and messages"
 aria-label="Search files and messages">
<select id="rule" aria-label="Rule"><option value="">All rules</option>{options}</select>
{toggles}<span id="shown" role="status"></span>
</div>
<div class="scroll" tabindex="0" role="region" aria-label="List of findings">
<table class="findings"><thead><tr><th>Severity</th><th>Finding</th><th>Where</th></tr></thead>
<tbody>
{rows}
</tbody></table></div>
<p class="note" id="empty" hidden>No finding matches these filters.</p>
</section>"""


def _finding(finding: Finding, source: Source) -> str:
    known = rule(finding.rule_id)
    severity = finding.severity.value
    related = ""
    if finding.related:
        items = "".join(f"<li>{_place(p, source)}</li>" for p in finding.related[:MAX_RELATED])
        hidden = len(finding.related) - MAX_RELATED
        more = f"<li>and {hidden:,} more in the JSON report</li>" if hidden > 0 else ""
        related = (
            f"<details><summary>{plural(len(finding.related), 'other place')}</summary>"
            f"<ul>{items}{more}</ul></details>"
        )
    where = _place(finding.location, source) if finding.location else ""
    return (
        f'<tr data-severity="{severity}" data-rule="{_e(finding.rule_id)}">'
        f'<td><span class="badge {severity}">{severity}</span></td>'
        f'<td><strong title="{_e(known.help)}">{_e(known.title)}</strong>{_e(finding.message)} '
        f'<span class="id">{_e(finding.rule_id)}</span></td><td>{where}{related}</td></tr>'
    )


def _place(location: Location, source: Source) -> str:
    text = f"<code>{_e(place(location))}</code>"
    url = file_url(source, location)
    return f'<a href="{_e(url)}">{text}</a>' if url else text


def _panels(report: Report) -> str:
    panels = (
        _hotspots(report),
        _complex_functions(report),
        _blast_radius(report),
        _clones(report),
        _vulnerable(report),
        _technologies(report),
        _languages(report),
        _hygiene(report),
    )
    return f'<div class="columns">{"".join(p for p in panels if p)}</div>'


def _panel(title: str, content: str) -> str:
    return f'<section class="panel"><h2>{title}</h2>{content}</section>\n'


def _table(columns: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    """``rows`` are HTML. A column whose name ends with ``#`` has numbers."""
    numeric = [c.endswith("#") for c in columns]

    def cells(tag: str, values: Sequence[str]) -> str:
        return "".join(
            f'<{tag} class="num">{value}</{tag}>' if number else f"<{tag}>{value}</{tag}>"
            for value, number in zip(values, numeric, strict=True)
        )

    head = cells("th", [c.rstrip("#") for c in columns])
    body = "".join(f"<tr>{cells('td', row)}</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _languages(report: Report) -> str:
    languages = [
        s
        for s in (report.structure.languages if report.structure else [])
        if s.type in (LanguageType.PROGRAMMING, LanguageType.MARKUP) and s.lines.code
    ]
    total = sum(s.lines.code for s in languages)
    bars = "".join(
        f'<div class="bar"><span>{_e(s.name)}</span>'
        f'<span class="meter"><i style="--v:{100 * s.lines.code / total:.1f}"></i></span>'
        f'<span class="num" title="{s.lines.code:,} lines">{s.lines.code / total:.1%}</span></div>'
        for s in languages[:TOP]
    )
    return _panel("Languages, by lines of code", bars) if bars else ""


def _hotspots(report: Report) -> str:
    history = report.history
    spots = [s for s in history.hotspots if s.commits > 1][:TOP] if history else []
    if not history or not spots:
        return ""
    by_path = {f.path: f for f in history.files}
    rows = []
    for spot in spots:
        top = by_path[spot.path].top_authors[0]
        rows.append(
            (
                _place(Location(path=spot.path), report.source),
                str(spot.commits),
                str(spot.max_complexity),
                _e(f"{top.name} {top.share:.0%}"),
            )
        )
    table = _table(("File", "Commits#", "Complexity#", "Main author"), rows)
    return _panel("Hotspots: change often and are complex", table)


def _vulnerable(report: Report) -> str:
    order = list(Severity)
    packages = sorted(
        (
            p
            for p in (report.dependencies.packages if report.dependencies else ())
            if p.vulnerabilities
        ),
        key=lambda p: (-order.index(p.vulnerabilities[0].severity), not p.direct, p.name),
    )
    if not packages:
        return ""
    rows = []
    for package in packages[:TOP]:
        worst = package.vulnerabilities[0]
        severity = worst.severity.value
        rows.append(
            (
                f'<span class="badge {severity}">{severity}</span>',
                f"<code>{_e(package.name)} {_e(package.version)}</code><br>"
                f"{'direct' if package.direct else 'transitive'}",
                _e(worst.summary or worst.id),
                f'<code class="version">{_e(worst.fixed)}</code>' if worst.fixed else "no fix",
            )
        )
    table = _table(("Severity", "Package", "Worst vulnerability", "Fixed in"), rows)
    return _panel("Vulnerable packages" + _of(len(packages)), table)


def _blast_radius(report: Report) -> str:
    ranked = sorted(
        (m for m in (report.architecture.files if report.architecture else ()) if m.dependents),
        key=lambda m: (-m.dependents, -m.fan_in, m.path),
    )[:TOP]
    if not ranked:
        return ""
    rows = [
        (_place(Location(path=m.path), report.source), f"{m.fan_in:,}", f"{m.dependents:,}")
        for m in ranked
    ]
    table = _table(("File", "Imported by#", "Reaches#"), rows)
    return _panel("Blast radius: files a change can reach", table)


def _complex_functions(report: Report) -> str:
    functions = sorted(
        ((fn, f.path) for f in report.files for fn in f.functions or ()),
        key=lambda item: (-item[0].complexity, item[1], item[0].line),
    )[:TOP]
    if not functions:
        return ""
    rows = [
        (
            f"<code>{_e(fn.name)}</code>",
            _place(Location(path=path, line=fn.line), report.source),
            str(fn.complexity),
        )
        for fn, path in functions
    ]
    return _panel("Most complex functions", _table(("Function", "Where", "Complexity#"), rows))


def _clones(report: Report) -> str:
    clones = report.duplication.clones if report.duplication else []
    if not clones:
        return ""
    rows = [
        (
            "<br>".join(_place(location, report.source) for location in c.locations[:2]),
            str(c.lines),
            str(len(c.locations)),
        )
        for c in clones[:TOP]
    ]
    table = _table(("First two places", "Lines#", "Copies#"), rows)
    return _panel("Largest repeated blocks" + _of(len(clones)), table)


def _technologies(report: Report) -> str:
    groups: dict[str, list[str]] = {}
    for technology in report.stack.technologies if report.stack else ():
        category = technology.category.value.replace("_", " ")
        version = f" {technology.version}" if technology.version else ""
        groups.setdefault("CI" if category == "ci" else category.capitalize(), []).append(
            f"{technology.name}{version}"
        )
    items = "".join(
        f"<dt>{category}</dt><dd>{_e(', '.join(names))}</dd>" for category, names in groups.items()
    )
    return _panel("Technologies", f'<dl class="chips">{items}</dl>') if items else ""


def _hygiene(report: Report) -> str:
    labels = {
        HygieneStatus.PRESENT: ("good", "yes"),
        HygieneStatus.MISSING: ("poor", "missing"),
        HygieneStatus.NOT_APPLICABLE: ("none", "does not apply"),
    }
    rows = []
    for check in report.structure.hygiene if report.structure else ():
        tone, label = labels[check.status]
        evidence = "<br>".join(f"<code>{_e(path)}</code>" for path in check.evidence[:2])
        name = "CI" if check.id == "ci" else check.id.capitalize()
        rows.append((name, f'<span class="badge {tone}">{label}</span>', evidence))
    return _panel("Project hygiene", _table(("Item", "Status", "Evidence"), rows)) if rows else ""


def _of(total: int) -> str:
    return f" ({TOP} of {total:,})" if total > TOP else ""
