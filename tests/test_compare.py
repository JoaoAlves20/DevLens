from __future__ import annotations

import json
import re
from pathlib import Path

from typer.testing import CliRunner

from devlens.cli import app
from devlens.compare import at_least, compare, key
from devlens.health import measure_health
from devlens.report import CheckStatus, Finding, Location, Report, Severity, Source
from devlens.reports.markdown import render_comparison
from tests.test_health import dependencies, make_report, package

runner = CliRunner()
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def scored(*findings: Finding, **options: object) -> Report:
    report = make_report(*findings, **options)  # type: ignore[arg-type]
    return report.model_copy(update={"health": measure_health(report)})


def found(
    rule_id: str, severity: Severity, message: str, path: str | None = None, line: int = 1
) -> Finding:
    location = Location(path=path, line=line) if path else None
    return Finding(rule_id=rule_id, severity=severity, message=message, location=location)


COMPLEX = found("code.complex-function", Severity.MEDIUM, "parse has complexity 24", "a.py", 10)
CYCLE = found("architecture.cycle", Severity.HIGH, "2 files import each other", "b.py")
LICENSE = found("structure.missing-license", Severity.MEDIUM, "No LICENSE file")


def test_a_finding_that_moved_or_grew_a_little_is_the_same() -> None:
    moved = COMPLEX.model_copy(update={"location": Location(path="a.py", line=40)})
    grew = COMPLEX.model_copy(update={"message": "parse has complexity 27"})
    worse = grew.model_copy(update={"severity": Severity.HIGH})
    other = COMPLEX.model_copy(update={"location": Location(path="c.py", line=10)})

    assert key(moved) == key(grew) == key(COMPLEX)
    assert key(worse) != key(COMPLEX)
    assert key(other) != key(COMPLEX)


def test_new_and_resolved_findings() -> None:
    base = scored(COMPLEX, LICENSE)
    moved = COMPLEX.model_copy(update={"location": Location(path="a.py", line=12)})
    head = scored(moved, CYCLE, CYCLE)

    comparison = compare(base, head)

    assert comparison.new == [CYCLE, CYCLE]
    assert comparison.resolved == [LICENSE]
    assert at_least(comparison.new, Severity.HIGH) == [CYCLE, CYCLE]
    assert at_least([COMPLEX, LICENSE], Severity.HIGH) == []
    assert at_least([COMPLEX], Severity.MEDIUM) == [COMPLEX]


def test_the_score_changes_only_between_the_same_areas() -> None:
    base = scored()
    worse = scored(CYCLE, CYCLE, CYCLE)

    comparison = compare(base, worse)
    assert comparison.before == 100
    assert comparison.after is not None and comparison.after < 100
    assert comparison.change == comparison.after - 100
    architecture = next(a for a in comparison.areas if a.id == "architecture")
    assert architecture.change is not None and architecture.change < 0
    assert next(a for a in comparison.areas if a.id == "hygiene").change == 0

    # Without the vulnerability checks the dependencies are not measured: no change is shown.
    offline = scored(packages=dependencies(package("ok"), status=CheckStatus.OFFLINE))
    comparison = compare(offline, worse)
    assert comparison.change is None
    assert next(a for a in comparison.areas if a.id == "dependencies").change is None


def test_the_comment_shows_the_change_and_the_new_findings() -> None:
    source = Source(kind="remote", location="https://github.com/o/r", commit="b" * 40)
    base = scored(COMPLEX, LICENSE).model_copy(update={"source": source})
    head = scored(COMPLEX, CYCLE).model_copy(
        update={"source": source.model_copy(update={"commit": "c" * 40})}
    )

    text = render_comparison(compare(base, head))

    assert "## DevLens: [o/r](https://github.com/o/r)" in text
    assert re.search(r"### Health score: 97 → \d+/100 \([A-E]\), 🔴 \u2212\d+", text)
    assert "| Architecture | 100 |" in text
    assert "### New findings (1)" in text
    assert "**Import cycle**" in text
    assert "/blob/" + "c" * 40 + "/b.py" in text
    assert "✅ 1 finding resolved." in text
    assert "`bbbbbbb` → `ccccccc`" in text


def test_the_comment_escapes_the_text_of_the_repository() -> None:
    message = "@someone [x](https://e.vil) #12"
    hostile = found("code.complex-function", Severity.HIGH, message, "x.py")
    text = render_comparison(compare(scored(), scored(hostile)))

    assert "@someone" not in text
    assert "](https://e.vil)" not in text
    assert "#12" not in text


def test_a_change_without_new_findings() -> None:
    text = render_comparison(compare(scored(COMPLEX), scored(COMPLEX)))

    assert "±0" in text
    assert "None: this change adds no findings." in text
    assert "No finding was resolved." in text


def test_the_command(tmp_path: Path) -> None:
    base = tmp_path / "base.json"
    head = tmp_path / "head.json"
    base.write_text(scored(COMPLEX).model_dump_json(), encoding="utf-8")
    head.write_text(scored(COMPLEX, CYCLE).model_dump_json(), encoding="utf-8")

    result = runner.invoke(app, ["compare", str(base), str(head)])
    assert result.exit_code == 0, result.output
    output = ANSI.sub("", result.output)
    assert re.search(r"Health score  97 → \d+  \(-\d+\)", output)
    assert "New findings (1)" in output
    assert "architecture.cycle" in output

    result = runner.invoke(app, ["compare", str(base), str(head), "-f", "markdown"])
    assert result.output.startswith("## DevLens:")

    result = runner.invoke(app, ["compare", str(base), str(head), "-f", "json"])
    data = json.loads(result.output)
    assert data["before"] == 97
    assert data["change"] == data["after"] - 97
    assert [f["rule_id"] for f in data["new"]] == ["architecture.cycle"]
    assert data["resolved"] == []
    assert {a["id"] for a in data["areas"]} >= {"architecture", "hygiene"}

    comment = tmp_path / "comment.md"
    result = runner.invoke(
        app, ["compare", str(base), str(head), "-o", str(comment), "--fail-on", "high"]
    )
    assert result.exit_code == 1
    assert "1 new finding high or more severe" in ANSI.sub("", result.output)
    assert comment.read_text(encoding="utf-8").startswith("## DevLens:")

    result = runner.invoke(app, ["compare", str(base), str(head), "--fail-on", "critical"])
    assert result.exit_code == 0


def test_the_command_refuses_what_is_not_a_report(tmp_path: Path) -> None:
    other = tmp_path / "other.json"
    other.write_text("{}", encoding="utf-8")

    result = runner.invoke(app, ["compare", str(other), str(other)])

    assert result.exit_code == 1
    # The terminal wraps the message where the temporary path ends: compare without line breaks.
    message = " ".join(ANSI.sub("", result.output).split())
    assert "is not a report of this DevLens version" in message
