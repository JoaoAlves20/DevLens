"""The Portuguese of the HTML report: nothing the analyzers write may stay in English."""

from __future__ import annotations

import re
from pathlib import Path
from string import Formatter

import pytest

from devlens.analyze import analyze
from devlens.health import measure_health
from devlens.report import (
    CheckStatus,
    Finding,
    History,
    HistoryStatus,
    Location,
    Report,
    Severity,
    TechnologyCategory,
)
from devlens.reports import portuguese, render_html
from devlens.rules import RULES
from tests.conftest import requires_git, run_git
from tests.test_cache import Osv
from tests.test_health import dependencies, finding, make_report, package

EVERYTHING = """
[thresholds]
large_file = { low = 5, medium = 1000 }
god_module = { fan_in = 1, fan_out = 1 }
complex_function = { medium = 6, high = 40 }
complex_action = { low = 2 }
fat_controller = { low = { lines = 1, methods = 1 }, medium = { lines = 400, methods = 40 } }
fat_model = { low = { lines = 1, methods = 1 }, medium = { lines = 600, methods = 60 } }
hotspot = { low = { commits = 1, complexity = 1 }, medium = { commits = 20, complexity = 20 } }

[[layers]]
name = "top"
paths = ["src/a.py"]

[[layers]]
name = "bottom"
paths = ["src/b.py"]
"""


def write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    run_git(root, "init", "--quiet")
    run_git(root, "add", "--all")
    run_git(root, "commit", "--quiet", "-m", "initial")
    return root


def ruby(kind: str, branches: int) -> str:
    body = "\n".join(f"    return {i} if x == {i}" for i in range(branches))
    return f"class {kind}\n  def show(x)\n{body}\n  end\n\n  def other\n  end\nend\n"


@requires_git
def test_every_rule_is_translated_as_the_analyzers_write_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("devlens.dependencies.HttpClient", Osv)
    monkeypatch.setattr(Osv, "vulnerable", True)
    monkeypatch.setattr(Osv, "latest", "4.1.0")
    copy = "\n".join(f"    total = total + values[{i}] * weights[{i}]" for i in range(12))
    branches = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(9))
    busy = write(
        tmp_path / "busy",
        {
            "src/__init__.py": "",
            "src/a.py": f"from src import b\n\n\ndef busy(x):\n{branches}\n",
            "src/b.py": "from src import a\n\n\ndef f():\n    return a\n",
            "src/one.py": f"def compute(values, weights, total):\n{copy}\n    return total\n",
            "src/two.py": f"def compute(values, weights, total):\n{copy}\n    return total\n",
            "requirements.txt": "flask==3.0.0\n",
            "Gemfile": 'gem "rails", "7.0.0"\n',
            "app/controllers/posts_controller.rb": ruby("PostsController", 4),
            "app/models/post.rb": ruby("Post", 1),
        },
    )
    rules = tmp_path / "rules.toml"
    rules.write_text(EVERYTHING, encoding="utf-8")
    bare = write(
        tmp_path / "bare",
        {
            "devlens.toml": "not toml",
            "web/package.json": "{",
            "web/yarn.lock": "",
            "api/package-lock.json": "{",
            "api/package.json": "{}",
            "go.mod": "module x\n",
        },
    )

    findings = [
        *analyze(str(busy), config_file=rules).findings,
        *analyze(str(bare)).findings,
    ]

    assert {f.rule_id for f in findings} == set(RULES)
    english = [f.message for f in findings if not portuguese.message(f.rule_id, f.message)]
    assert english == []


@pytest.mark.parametrize(
    ("rule_id", "text", "expected"),
    [
        (
            "deps.vulnerable",
            "ip 2.0.0 (transitive) has 6 known vulnerabilities: A, B, C, D, E and 1 more; "
            "1 fixed in 2.0.1, the others have no fix yet",
            "ip 2.0.0 (transitivo) tem 6 vulnerabilidades conhecidas: A, B, C, D, E e mais 1; "
            "1 com correção em 2.0.1, as outras ainda sem correção",
        ),
        (
            "deps.vulnerable",
            "ip 2.0.0 has a known vulnerability: CVE-1; no fixed version yet",
            "ip 2.0.0 tem uma vulnerabilidade conhecida: CVE-1; ainda sem versão corrigida",
        ),
        (
            "deps.outdated",
            "yarn.lock: 2 direct dependencies are at least one major version behind: "
            "a 1.0.0 (latest 2.0.0), b 1.0.0 (latest 3.0.0)",
            "yarn.lock: 2 dependências diretas estão pelo menos uma versão principal atrás: "
            "a 1.0.0 (mais recente: 2.0.0), b 1.0.0 (mais recente: 3.0.0)",
        ),
        (
            "deps.unread-lockfile",
            "yarn.lock is larger than the file size limit, so its packages were not checked "
            "(raise --max-file-size)",
            "yarn.lock passa do limite de tamanho de arquivo, então os pacotes dele não foram "
            "verificados (aumente o --max-file-size)",
        ),
        (
            "duplication.clone",
            "12 lines at a.py:1 are repeated with renamed identifiers at b.py:1 and 3 more",
            "12 linhas em a.py:1 se repetem, com identificadores renomeados, em b.py:1 e mais 3",
        ),
        (
            "rails.eol-version",
            "Rails 8.0 (8.0.1) only gets security fixes, until 2027-01-31",
            "Rails 8.0 (8.0.1) só recebe correções de segurança, até 2027-01-31",
        ),
        (
            "rails.eol-version",
            "Rails 3.2 (3.2.1) no longer gets security fixes",
            "Rails 3.2 (3.2.1) não recebe mais correções de segurança",
        ),
        (
            "config.invalid",
            "devlens.toml is larger than 256 KB; the defaults were used",
            "devlens.toml tem mais de 256 KB; foram usados os padrões",
        ),
        (
            "structure.large-file",
            "{evil} {0.__class__}.py has 1,234 lines of code.",
            "{evil} {0.__class__}.py tem 1.234 linhas de código.",
        ),
        ("structure.large-file", "a sentence of a newer version", None),
        ("future.rule", "anything", None),
    ],
)
def test_messages(rule_id: str, text: str, expected: str | None) -> None:
    assert portuguese.message(rule_id, text) == expected


def test_every_detail_of_the_score_is_translated() -> None:
    low, medium = Severity.LOW, Severity.MEDIUM
    history = History(
        status=HistoryStatus.FAILED, commits=0, bot_commits=0, authors=0, files=[], hotspots=[]
    )
    bad = package("bad", Severity.LOW)
    reports = [
        make_report(),
        make_report(finding("architecture.cycle", low), finding("code.complex-function", medium)),
        make_report(*[finding("architecture.cycle", low)] * 2),
        make_report(*[finding("architecture.cycle", Severity.INFO)] * 2),
        make_report(finding("architecture.cycle", low), *[finding("code.x", Severity.INFO)] * 3),
        make_report(supported=False, packages=dependencies(), missing=("ci", "readme", "docs")),
        make_report(packages=dependencies(unchecked=2)),
        make_report(packages=dependencies(bad, status=CheckStatus.OFFLINE)),
        make_report(packages=dependencies(bad, status=CheckStatus.FAILED)),
        make_report(packages=dependencies(bad, status=CheckStatus.PARTIAL, unchecked=1)),
        make_report(finding("deps.outdated", low), packages=dependencies(bad, package("ok"))),
        make_report(
            *[finding("deps.outdated", low)] * 2,
            packages=dependencies(bad, package("worse", medium), unchecked=3),
        ),
        make_report().model_copy(update={"history": history, "structure": None}),
    ]
    details = {a.detail for r in reports for a in measure_health(r).areas}

    assert [d for d in details if portuguese.detail(d) is None] == []
    assert portuguese.detail("5.7% of the code is repeated") == "5,7% do código se repete"
    assert portuguese.detail("7 of 8 items; missing: ci, docs") == (
        "7 de 8 itens; faltam: CI, documentação"
    )
    assert portuguese.detail("7 of 8 items; something new") is None


def test_both_languages_have_the_same_rules_and_values() -> None:
    def fields(text: str) -> set[str | None]:
        return {name for _, name, _, _ in Formatter().parse(text) if name}

    assert portuguese.RULES.keys() == RULES.keys()
    assert all(r.title and r.help for r in portuguese.RULES.values())
    assert all(fields(english) == fields(text) for english, text in portuguese.UI.items())
    for category in TechnologyCategory:
        name = category.value.replace("_", " ")
        assert ("CI" if name == "ci" else name.capitalize()) in portuguese.UI


def test_the_page_has_both_languages() -> None:
    hostile = '"><script>alert(1)</script>.py'
    text = render_html(
        _with_score(
            make_report(
                Finding(
                    rule_id="structure.large-file",
                    severity=Severity.MEDIUM,
                    message=f"{hostile} has 1,234 lines of code.",
                    location=Location(path=hostile),
                )
            )
        )
    )

    assert '<span data-pt="Nota de saúde">Health score</span>' in text
    assert 'placeholder="Search files and messages" data-pt-placeholder="Buscar' in text
    assert "script&gt;.py tem 1.234 linhas de código." in text
    assert text.count("<script>") == 1
    # Without its script the page is in English, and offers no button that does nothing.
    assert '<html lang="en">' in text
    assert re.search(r'id="language"[^>]* hidden>', text)


def test_a_message_without_a_translation_stays_in_english() -> None:
    text = render_html(_with_score(make_report(finding("future.rule", Severity.LOW))))

    assert "future.rule (1)" in text
    assert 'data-pt="None"' not in text


def _with_score(report: Report) -> Report:
    return report.model_copy(update={"health": measure_health(report)})
