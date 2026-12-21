from __future__ import annotations

import base64
import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from devlens.analyze import analyze
from devlens.cli import app
from devlens.health import measure_health
from devlens.report import (
    AuthorShare,
    Finding,
    History,
    HistoryStatus,
    Location,
    Report,
    Severity,
    Source,
)
from devlens.reports import render_html, render_markdown, render_sarif
from devlens.reports.common import display_name, file_url
from devlens.rules import RULES
from tests.test_health import dependencies, make_report, package

runner = CliRunner()
ROOT = Path(__file__).resolve().parent.parent
COMMIT = "a" * 40
REMOTE = Source(
    kind="remote", location="https://github.com/owner/repo", commit=COMMIT, branch="main"
)
HOSTILE_PATH = 'a|b`c`/<script>alert(1)</script>"[x](y).py'
HOSTILE_TEXT = (
    "<img src=x onerror=alert(1)> [click](https://evil.example) @someone #12 | **bold** `code`\n"
    "# title & www.evil.example"
)


@pytest.fixture
def project(tmp_path: Path) -> Report:
    """A real analysis with something in every section."""
    root = tmp_path / "shop"
    (root / "src").mkdir(parents=True)
    branches = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(25))
    (root / "src" / "busy.py").write_text(
        f"from src import other\n\n\ndef busy(x):\n{branches}\n    return x\n", encoding="utf-8"
    )
    (root / "src" / "other.py").write_text("from src import busy\n", encoding="utf-8")
    (root / "src" / "__init__.py").write_text("", encoding="utf-8")
    copy = "\n".join(f"    total = total + values[{i}] * weights[{i}]" for i in range(12))
    for name in ("one", "two"):
        (root / "src" / f"{name}.py").write_text(
            f"def compute(values, weights, total):\n{copy}\n    return total\n", encoding="utf-8"
        )
    (root / "README.md").write_text("# Shop\n", encoding="utf-8")
    (root / "requirements.txt").write_text("flask==3.0.0\n", encoding="utf-8")
    return analyze(str(root), offline=True)


def hostile(source: Source = REMOTE) -> Report:
    findings = [
        Finding(
            rule_id="code.complex-function",
            severity=Severity.HIGH,
            message=HOSTILE_TEXT,
            location=Location(path=HOSTILE_PATH, line=3, end_line=9),
            related=[Location(path=HOSTILE_PATH, line=20)] * 60,
        ),
        Finding(rule_id="structure.missing-license", severity=Severity.LOW, message="No license"),
    ]
    vulnerable = package("<b>pkg</b>", Severity.CRITICAL)
    report = make_report(*findings, packages=dependencies(vulnerable))
    return report.model_copy(update={"source": source, "health": measure_health(report)})


class Page(HTMLParser):
    """The tags, attributes and text of a page."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.text = ""
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data: str) -> None:
        self.text += data


# ---------------------------------------------------------------- common


def test_every_documented_rule_has_a_name() -> None:
    docs = (ROOT / "docs" / "report-format.md").read_text(encoding="utf-8")
    table = docs.split("### Rules")[1].split("\n## ")[0]
    documented = set()
    for row in re.findall(r"^\| (`[^|]*) \|", table, re.MULTILINE):
        first, *others = re.findall(r"`([^`]+)`", row)
        documented |= {first, *(first.rsplit("-", 1)[0] + suffix for suffix in others)}

    assert set(RULES) == documented


def test_a_local_folder_is_named_without_its_path() -> None:
    assert display_name(Source(kind="local", location="C:\\Users\\me\\work\\shop")) == "shop"
    assert display_name(Source(kind="local", location="/home/me/shop")) == "shop"
    assert display_name(Source(kind="local", location="/")) == "repository"
    assert display_name(REMOTE) == "owner/repo"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/o/r", f"https://github.com/o/r/blob/{COMMIT}/a%20b.py#L3"),
        ("https://gitlab.com/g/s/r.git", f"https://gitlab.com/g/s/r/-/blob/{COMMIT}/a%20b.py#L3"),
        ("https://git.example.com/o/r", None),
    ],
)
def test_links_to_the_analyzed_commit(url: str, expected: str | None) -> None:
    source = Source(kind="remote", location=url, commit=COMMIT)

    assert file_url(source, Location(path="a b.py", line=3)) == expected
    assert file_url(source.model_copy(update={"commit": None}), Location(path="a.py")) is None


# ---------------------------------------------------------------- HTML


def test_html_shows_the_whole_analysis(project: Report) -> None:
    page = Page(render_html(project))

    for expected in (
        "shop",
        "Complex function",
        "Import cycle",
        "Duplicated code",
        "src/busy.py:4",
        "Partial score. Not measured: Dependencies.",
        "Most complex functions",
        "Blast radius",
        "Largest repeated blocks",
        "Technologies",
        "Project hygiene",
    ):
        assert expected in page.text
    assert str(project.source.location) not in page.text


def test_html_needs_nothing_from_outside(project: Report) -> None:
    page = Page(render_html(project))

    assert not [t for t, _ in page.tags if t in ("link", "img", "iframe", "object", "base")]
    assert not [a for _, a in page.tags if "src" in a or any(k.startswith("on") for k in a)]


def test_html_only_runs_its_own_script() -> None:
    text = render_html(hostile())
    script = text.rsplit("<script>", 1)[1].split("</script>")[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    page = Page(text)
    policy = next(a["content"] for _, a in page.tags if "http-equiv" in a)

    assert policy is not None
    assert f"script-src 'sha256-{digest}'" in policy
    assert "default-src 'none'" in policy


def test_html_escapes_the_repository() -> None:
    page = Page(render_html(hostile()))
    names = [t for t, _ in page.tags]

    assert names.count("script") == 1
    assert "img" not in names
    assert "<b>pkg" not in render_html(hostile())
    assert HOSTILE_PATH in page.text
    assert "<b>pkg</b> 1.0.0" in page.text
    hosts = {str(a["href"]).split("/")[2] for t, a in page.tags if t == "a"}
    assert hosts == {"github.com"}
    assert "and 10 more in the JSON report" in page.text


def test_html_has_no_character_a_file_cannot_hold() -> None:
    report = hostile(Source(kind="local", location="/work/a\x00\ud800b"))

    render_html(report).encode("utf-8")
    assert "\x00" not in render_html(report)


def test_html_with_authors_and_without_findings(project: Report) -> None:
    author = AuthorShare(name="<i>Ana</i>", commits=3, share=0.75)
    history = History.model_validate(
        {
            "status": HistoryStatus.COMPLETE,
            "commits": 4,
            "bot_commits": 0,
            "authors": 2,
            "files": [
                {
                    "path": "src/busy.py",
                    "commits": 4,
                    "last_change": project.generated_at,
                    "authors": 2,
                    "top_authors": [author],
                }
            ],
            "hotspots": [{"path": "src/busy.py", "commits": 4, "max_complexity": 26, "score": 104}],
        }
    )

    page = Page(render_html(project.model_copy(update={"history": history, "findings": []})))

    assert "<i>Ana</i> 75%" in page.text
    assert "None." in page.text
    assert "filters" not in {a.get("id") for _, a in page.tags}


# ---------------------------------------------------------------- Markdown


def test_markdown_is_a_summary(project: Report) -> None:
    text = render_markdown(project)

    assert text.startswith("## DevLens: shop\n")
    assert "· partial" in text
    assert "Not measured: dependencies." in text
    assert "| Dependencies | - | 25% |" in text
    assert "`src/busy.py:4`" in text
    assert str(project.source.location) not in text


def test_markdown_says_how_many_findings_are_missing() -> None:
    many = [
        Finding(rule_id="code.complex-function", severity=Severity.LOW, message="x" * 5000)
    ] * 5000

    text = render_markdown(make_report(*many))

    assert "4,990 more" in text
    assert len(text) < 65_536


def test_markdown_escapes_the_repository() -> None:
    text = render_markdown(hostile())
    row = next(line for line in text.splitlines() if "Complex function" in line)

    assert "<img" not in text
    assert "](https://evil" not in text
    assert "@someone" not in text
    assert " #12" not in text
    assert "\\*\\*bold\\*\\*" in row
    # Three cells: no ``|`` of the repository opens another one.
    assert len(re.findall(r"(?<!\\)\|", row)) == 4
    assert f"/blob/{COMMIT}/a%7Cb%60c%60/%3Cscript%3E" in row


def test_markdown_without_findings_or_score() -> None:
    report = make_report(supported=False, packages=dependencies())

    text = render_markdown(report.model_copy(update={"health": measure_health(report)}))

    assert "Health score: not available" in text
    assert "None." in text


# ---------------------------------------------------------------- SARIF


def sarif_run(report: Report) -> dict[str, Any]:
    document = json.loads(render_sarif(report))
    assert document["version"] == "2.1.0"
    [run] = document["runs"]
    assert isinstance(run, dict)
    return run


def test_sarif_has_every_finding(project: Report) -> None:
    run = sarif_run(project)
    rules = [r["id"] for r in run["tool"]["driver"]["rules"]]

    assert [r["ruleId"] for r in run["results"]] == [f.rule_id for f in project.findings]
    assert all(rules[r["ruleIndex"]] == r["ruleId"] for r in run["results"])
    assert len(rules) == len(set(rules))
    assert run["properties"]["health"]["partial"] is True
    assert "versionControlProvenance" not in run


@pytest.mark.parametrize(
    ("severity", "level"),
    [
        (Severity.INFO, "note"),
        (Severity.LOW, "note"),
        (Severity.MEDIUM, "warning"),
        (Severity.HIGH, "error"),
        (Severity.CRITICAL, "error"),
    ],
)
def test_sarif_levels_match_d032(severity: Severity, level: str) -> None:
    report = make_report(Finding(rule_id="deps.vulnerable", severity=severity, message="m"))

    [result] = sarif_run(report)["results"]

    assert result["level"] == level
    assert result["properties"]["severity"] == severity.value


def test_sarif_places_and_messages() -> None:
    run = sarif_run(hostile())
    first, second = run["results"]
    place = first["locations"][0]["physicalLocation"]

    assert place["region"] == {"startLine": 3, "endLine": 9}
    assert " " not in place["artifactLocation"]["uri"]
    assert "<" not in place["artifactLocation"]["uri"]
    assert "\\[click\\](" in first["message"]["text"]
    assert [r["id"] for r in first["relatedLocations"][:2]] == [1, 2]
    # GitHub refuses a file with a result that has no place.
    readme = second["locations"][0]["physicalLocation"]
    assert readme["artifactLocation"]["uri"] == "README.md"
    assert run["versionControlProvenance"] == [
        {"repositoryUri": REMOTE.location, "revisionId": COMMIT, "branch": "main"}
    ]


# ---------------------------------------------------------------- command line


def test_one_analysis_writes_every_format(sample_project: Path, tmp_path: Path) -> None:
    outputs = [tmp_path / f"report.{e}" for e in ("json", "html", "md", "sarif")]
    options = [part for path in outputs for part in ("-o", str(path))]

    result = runner.invoke(app, ["analyze", str(sample_project), "--offline", *options])

    assert result.exit_code == 0, result.output
    assert result.stdout == ""
    texts = [path.read_text(encoding="utf-8") for path in outputs]
    assert Report.model_validate_json(texts[0]).health is not None
    assert texts[1].startswith("<!DOCTYPE html>")
    assert texts[2].startswith("## DevLens: project")
    assert json.loads(texts[3])["version"] == "2.1.0"


@pytest.mark.parametrize(
    ("fmt", "start"), [("html", "<!DOCTYPE html>"), ("markdown", "## DevLens"), ("sarif", "{")]
)
def test_a_report_to_stdout(sample_project: Path, fmt: str, start: str) -> None:
    result = runner.invoke(app, ["analyze", str(sample_project), "--offline", "--format", fmt])

    assert result.exit_code == 0, result.output
    assert result.stdout.startswith(start)


def test_the_format_option_is_for_one_file(sample_project: Path, tmp_path: Path) -> None:
    one = str(tmp_path / "report.txt")

    single = runner.invoke(
        app, ["analyze", str(sample_project), "--offline", "-f", "markdown", "-o", one]
    )
    several = runner.invoke(
        app, ["analyze", str(sample_project), "-f", "html", "-o", one, "-o", "b.html"]
    )

    assert single.exit_code == 0, single.output
    assert Path(one).read_text(encoding="utf-8").startswith("## DevLens")
    assert several.exit_code == 2


def test_the_summary_starts_with_the_score(sample_project: Path) -> None:
    result = runner.invoke(app, ["analyze", str(sample_project), "--offline"])

    assert result.exit_code == 0, result.output
    assert "Health score" in result.stdout
    assert "Architecture" in result.stdout
