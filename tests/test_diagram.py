from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest

from devlens.analyze import analyze
from devlens.diagram import (
    MAX_NODES,
    DiagramError,
    DiagramFormat,
    auto_groups,
    folder,
    render,
)
from devlens.report import Edge, Graph, ImportRef, Report


def project(root: Path, files: dict[str, str]) -> Path:
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


@pytest.fixture
def report(tmp_path: Path) -> Report:
    """web -> core -> db, a cycle between core and util, and db importing web (a violation)."""
    root = project(
        tmp_path / "repo",
        {
            "devlens.toml": (
                "[[layers]]\nname = 'web'\npaths = ['src/web/**']\n"
                "[[layers]]\nname = 'core'\npaths = ['src/core/**']\n"
                "[[layers]]\nname = 'db'\npaths = ['src/db/**']\n"
            ),
            "src/web/__init__.py": "",
            "src/web/views.py": "from core import service\nfrom core import rules\n",
            "src/core/__init__.py": "",
            "src/core/service.py": "from db import tables\nfrom util import helpers\n",
            "src/core/rules.py": "",
            "src/util/__init__.py": "",
            "src/util/helpers.py": "from core import service\n",
            "src/db/__init__.py": "",
            "src/db/tables.py": "from web import views\n",
            "main.py": "from web import views\n",
        },
    )
    return analyze(str(root))


def test_folder() -> None:
    assert folder("a/b/c/d.py", 2) == "a/b"
    assert folder("a/d.py", 2) == "a"
    assert folder("d.py", 3) == "."


def test_mermaid(report: Report) -> None:
    text = render(report, DiagramFormat.MERMAID, depth=2)

    assert text.startswith("%% DevLens ")
    assert "folders up to depth 2" in text
    assert "flowchart TB" in text
    # Layers are groups, in their order, with the folders entirely inside them.
    groups = re.findall(r'subgraph layer\d+\["(\w+)"\]', text)
    assert groups == ["web", "core", "db"]
    assert '["src/web<br/><small>2 files</small>"]' in text
    arrows = re.findall(r"(n\d+) (-->|-\.->)\|(\d+)\| (n\d+)", text)
    names = dict(re.findall(r'(n\d+)\["([^<]+)<br/>', text))
    readable = {(names[a], names[b]): (link, int(n)) for a, link, n, b in arrows}
    assert readable[("src/web", "src/core")] == ("-->", 2)
    assert readable[("src/db", "src/web")] == ("-.->", 1)  # db imports web: a violation
    styles = re.findall(r"linkStyle (\d+) stroke:(#\w+)", text)
    colors = {list(readable)[int(i)]: color for i, color in styles}
    assert colors[("src/core", "src/util")] == "#e5534b"  # part of the core/util cycle
    assert colors[("src/db", "src/web")] in ("#e5534b", "#d29922")


def test_dot(report: Report) -> None:
    text = render(report, DiagramFormat.DOT, depth=2)

    assert text.startswith("// DevLens ")
    assert text.rstrip().endswith("}")
    assert text.count("subgraph cluster_") == 3
    assert 'label="src/web\\n2 files"' in text
    assert "style=dashed" in text
    assert 'color="#e5534b"' in text
    assert text.count("{") == text.count("}")


def test_automatic_grouping_of_a_project(report: Report) -> None:
    text = render(report, DiagramFormat.MERMAID)

    assert "folders opened to fit 30 nodes" in text
    assert "src/core" in text  # src was opened


def test_auto_groups_open_the_folders_with_the_most_imports() -> None:
    paths = [f"spec/s{i}.rb" for i in range(40)] + [
        f"app/{kind}/f{i}.rb" for kind in ("models", "controllers") for i in range(3)
    ]
    paths += [f"db/migrate/m{i}.rb" for i in range(50)] + [f"db/{x}/x.rb" for x in "abcdefgh"]
    degrees = Counter({p: 5 for p in paths if p.startswith(("app/", "spec/"))})

    group = auto_groups(paths, degrees)

    nodes = set(group.values())
    assert len(nodes) <= MAX_NODES
    assert {"app/models", "app/controllers"} <= nodes
    assert "spec" in nodes  # tests are never opened


def test_auto_groups_respect_the_limit() -> None:
    paths = [f"pkg{i}/sub{j}/f.py" for i in range(MAX_NODES) for j in range(2)]

    group = auto_groups(paths)

    # Opening any folder would go over the limit.
    assert set(group.values()) == {f"pkg{i}" for i in range(MAX_NODES)}


def test_nothing_to_draw(tmp_path: Path) -> None:
    empty = analyze(str(project(tmp_path / "docs", {"README.md": "# x\n"})))

    with pytest.raises(DiagramError, match="no import graph"):
        render(empty, DiagramFormat.MERMAID)


def test_names_are_escaped(report: Report) -> None:
    # Built in memory: Windows does not allow quotes in file names.
    odd = report.model_copy(
        update={
            "graph": Graph(
                nodes=['we"ird/a.py', "main.py"],
                edges=[
                    Edge(
                        source="main.py",
                        target='we"ird/a.py',
                        imports=[ImportRef(module="a", line=1)],
                    )
                ],
                external=[],
            ),
            "architecture": None,
        }
    )

    assert "we#quot;ird" in render(odd, DiagramFormat.MERMAID)
    assert 'we\\"ird' in render(odd, DiagramFormat.DOT)


def test_auto_groups_go_through_a_single_subfolder() -> None:
    paths = ["src/pkg/a/x.py", "src/pkg/b/y.py", "src/pkg/z.py", "tests/test_x.py"]

    group = auto_groups(paths)

    assert sorted(set(group.values())) == ["src/pkg", "src/pkg/a", "src/pkg/b", "tests"]
